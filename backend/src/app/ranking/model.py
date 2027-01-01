"""The two small transformer models, written out in plain PyTorch.

Both are MiniLM: a BERT encoder with 6 layers of width 384, about 22 million numbers.

- A **cross-encoder** reads the requirement and the passage together and gives one score. Each word
  of one can look at each word of the other, so it is accurate, and it must run once per pair.
- A **bi-encoder** turns each text into a vector on its own and compares the vectors. Cheap, but
  neither text knows what it will be compared with.

Module names follow the names inside the published weight files, so they load directly."""

import json
import struct
from collections.abc import Sequence
from pathlib import Path

import torch
from safetensors.torch import load_file
from tokenizers import Encoding, Tokenizer
from torch import Tensor, nn
from torch.nn import functional

WIDTH, HEADS, LAYERS, INNER, WORDS = 384, 12, 6, 1536, 30522
MAX_TOKENS = 512  # the model has no position numbers beyond this


class Embeddings(nn.Module):
    """Turns token numbers into vectors: what the token is, where it stands, which text it is in."""

    def __init__(self, width: int, words: int, dropout: float) -> None:
        super().__init__()
        self.word_embeddings = nn.Embedding(words, width)
        self.position_embeddings = nn.Embedding(MAX_TOKENS, width)
        self.token_type_embeddings = nn.Embedding(2, width)
        self.LayerNorm = nn.LayerNorm(width, eps=1e-12)
        self.dropout = nn.Dropout(dropout)

    def forward(self, tokens: Tensor, types: Tensor) -> Tensor:
        places = torch.arange(tokens.shape[1], device=tokens.device)
        mixed = self.word_embeddings(tokens) + self.token_type_embeddings(types)
        out: Tensor = self.dropout(self.LayerNorm(mixed + self.position_embeddings(places)))
        return out


class SelfAttention(nn.Module):
    """Each token asks a question (query) of every token's label (key) and takes a mix of their
    contents (value). `HEADS` such mixes run side by side."""

    def __init__(self, width: int) -> None:
        super().__init__()
        self.query = nn.Linear(width, width)
        self.key = nn.Linear(width, width)
        self.value = nn.Linear(width, width)

    def forward(self, x: Tensor, mask: Tensor) -> Tensor:
        batch, length, width = x.shape

        def split(y: Tensor) -> Tensor:
            return y.view(batch, length, HEADS, width // HEADS).transpose(1, 2)

        mixed = functional.scaled_dot_product_attention(
            split(self.query(x)), split(self.key(x)), split(self.value(x)), attn_mask=mask
        )
        return mixed.transpose(1, 2).reshape(batch, length, width)


class Output(nn.Module):
    """Adds the new result to what came in, then evens out the scale."""

    def __init__(self, inner: int, width: int, dropout: float) -> None:
        super().__init__()
        self.dense = nn.Linear(inner, width)
        self.LayerNorm = nn.LayerNorm(width, eps=1e-12)
        self.dropout = nn.Dropout(dropout)

    def forward(self, new: Tensor, old: Tensor) -> Tensor:
        out: Tensor = self.LayerNorm(old + self.dropout(self.dense(new)))
        return out


class Layer(nn.Module):
    def __init__(self, width: int, inner: int, dropout: float) -> None:
        super().__init__()
        self.attention = nn.ModuleDict(
            {"self": SelfAttention(width), "output": Output(width, width, dropout)}
        )
        self.intermediate = nn.ModuleDict({"dense": nn.Linear(width, inner)})
        self.output = Output(inner, width, dropout)

    def forward(self, x: Tensor, mask: Tensor) -> Tensor:
        x = self.attention["output"](self.attention["self"](x, mask), x)
        out: Tensor = self.output(functional.gelu(self.intermediate["dense"](x)), x)
        return out


class Stack(nn.Module):
    def __init__(self, layers: Sequence[Layer]) -> None:
        super().__init__()
        self.layer = nn.ModuleList(layers)

    def forward(self, x: Tensor, mask: Tensor) -> Tensor:
        for layer in self.layer:
            x = layer(x, mask)
        return x


class Encoder(nn.Module):
    def __init__(
        self,
        width: int = WIDTH,
        layers: int = LAYERS,
        inner: int = INNER,
        words: int = WORDS,
        dropout: float = 0.1,
    ) -> None:
        super().__init__()
        self.embeddings = Embeddings(width, words, dropout)
        self.encoder = Stack([Layer(width, inner, dropout) for _ in range(layers)])
        self.pooler = nn.ModuleDict({"dense": nn.Linear(width, width)})

    def forward(self, tokens: Tensor, mask: Tensor, types: Tensor) -> Tensor:
        seen = mask[:, None, None, :].bool()  # nobody may look at the padding
        out: Tensor = self.encoder(self.embeddings(tokens, types), seen)
        return out


class CrossEncoder(nn.Module):
    def __init__(
        self, encoder: Encoder | None = None, width: int = WIDTH, dropout: float = 0.1
    ) -> None:
        super().__init__()
        self.bert = encoder or Encoder(dropout=dropout)
        self.classifier = nn.Linear(width, 1)

    def forward(self, tokens: Tensor, mask: Tensor, types: Tensor) -> Tensor:
        """One number per pair, higher is better. Not a probability."""
        first = self.bert(tokens, mask, types)[:, 0]  # the [CLS] token stands for the whole input
        pooled = torch.tanh(self.bert.pooler["dense"](first))
        out: Tensor = self.classifier(pooled).squeeze(-1)
        return out


class TooLong(ValueError):
    """Text that would have to be cut. Cutting without telling anyone is never done here."""


class UnsafeWeights(ValueError):
    pass


def load_weights(path: Path) -> dict[str, Tensor]:
    """Only safetensors: a plain table of numbers. A pickle file can run code when opened."""
    with path.open("rb") as file:
        head = file.read(8)
        size = struct.unpack("<Q", head)[0] if len(head) == 8 else 0
        header = file.read(size) if 2 <= size <= 1_000_000 else b""
    try:
        good = path.suffix == ".safetensors" and isinstance(json.loads(header), dict)
    except ValueError:
        good = False
    if not good:
        raise UnsafeWeights(f"{path.name} is not a safetensors file")
    return load_file(path)


def load_into(model: nn.Module, weights: dict[str, Tensor], *, partial: bool = False) -> None:
    """Every number must have a place. Unless `partial`, every place must get a number too."""
    found = {k: v.float() for k, v in weights.items() if not k.endswith("position_ids")}
    missing, unexpected = model.load_state_dict(found, strict=False)
    if unexpected or (missing and not partial):
        raise UnsafeWeights(f"these weights belong to another model: {[*unexpected, *missing][:3]}")


class Pairs:
    """Turns (requirement, passage) into the numbers the model reads."""

    def __init__(self, tokenizer: Path) -> None:
        loaded = Tokenizer.from_file(str(tokenizer))
        # The published files ask for cutting at 128 or 512 tokens, without a word. Not here.
        loaded.truncation = None
        loaded.padding = None
        self.tokenizer = loaded.compile()

    def count(self, text: str) -> int:
        return len(self.tokenizer.encode(text, add_special_tokens=False).ids)

    def read(self, pairs: Sequence[tuple[str, str | None]]) -> list[Encoding]:
        coded = [self.tokenizer.encode(a if b is None else (a, b)) for a, b in pairs]
        longest = max((len(c.ids) for c in coded), default=0)
        if longest > MAX_TOKENS:
            raise TooLong(f"{longest} tokens, the model reads {MAX_TOKENS}")
        return coded

    @staticmethod
    def pad(
        coded: Sequence[Encoding], device: torch.device | str = "cpu"
    ) -> tuple[Tensor, Tensor, Tensor]:
        """Equal lengths, as a tensor needs. The mask tells the model what is only filling."""
        longest = max(len(c.ids) for c in coded)

        def fill(rows: list[list[int]]) -> Tensor:
            return torch.tensor([r + [0] * (longest - len(r)) for r in rows], device=device)

        return (
            fill([c.ids for c in coded]),
            fill([c.attention_mask for c in coded]),
            fill([c.type_ids for c in coded]),
        )

    def batch(
        self, pairs: Sequence[tuple[str, str | None]], device: torch.device | str = "cpu"
    ) -> tuple[Tensor, Tensor, Tensor]:
        return self.pad(self.read(pairs), device)


class Scorer:
    """A loaded cross-encoder, ready to score on the CPU."""

    def __init__(self, folder: Path, tuned: Path | None = None, version: str = "") -> None:
        self.pairs = Pairs(folder / "tokenizer.json")
        self.model = CrossEncoder()
        load_into(self.model, load_weights(folder / "model.safetensors"))
        if tuned:  # holds only the layers that training changed
            load_into(self.model, load_weights(tuned), partial=True)
        self.model.eval()
        self.version = version

    @torch.inference_mode()
    def raw(self, pairs: Sequence[tuple[str, str]], batch_size: int = 8) -> list[float]:
        """Scores in the order given. Pairs of similar length run together: in batches of 32 in
        the given order the filling was more than half of the work."""
        coded = self.pairs.read(pairs)
        order = sorted(range(len(pairs)), key=lambda i: (len(coded[i].ids), i))
        out = [0.0] * len(pairs)
        for at in range(0, len(order), batch_size):
            rows = order[at : at + batch_size]
            found = self.model(*self.pairs.pad([coded[i] for i in rows]))
            for i, score in zip(rows, found.tolist(), strict=True):
                out[i] = score
        return out

    def score(self, pairs: Sequence[tuple[str, str]]) -> list[float]:
        """Between 0 and 1. Rounded, so that the last digits of the arithmetic never decide."""
        return [round(x, 4) for x in torch.sigmoid(torch.tensor(self.raw(pairs))).tolist()]


class BiEncoder:
    """A baseline only."""

    def __init__(self, folder: Path) -> None:
        self.pairs = Pairs(folder / "tokenizer.json")
        self.model = Encoder()
        load_into(self.model, load_weights(folder / "model.safetensors"))
        self.model.eval()

    @torch.inference_mode()
    def embed(self, texts: Sequence[str], batch_size: int = 32) -> Tensor:
        out = []
        for at in range(0, len(texts), batch_size):
            tokens, mask, types = self.pairs.batch([(t, None) for t in texts[at : at + batch_size]])
            x = self.model(tokens, mask, types) * mask[:, :, None]
            out.append(functional.normalize(x.sum(1) / mask.sum(1, keepdim=True), dim=1))
        return torch.cat(out)
