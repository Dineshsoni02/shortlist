"""Turn an untrusted PDF or DOCX into plain lines of text.

`sandbox.py` runs in the worker and never opens a document itself. `child.py` runs in a
separate, restricted process and does the opening."""
