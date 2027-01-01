import { z } from "zod";

export const Me = z.object({ email: z.string(), csrf_token: z.string() });
export const Job = z.object({ id: z.uuid(), title: z.string(), resumes: z.number() });
export const JobPage = z.object({ items: z.array(Job), next: z.number().nullable() });
export const Status = z.enum(["queued", "running", "succeeded", "failed"]);
const Progress = {
  status: Status,
  stage: z.string(),
  progress: z.number(),
  reason: z.string().nullable(),
};
export const Resume = z.object({
  id: z.uuid(),
  filename: z.string(),
  already_had: z.boolean(),
  ...Progress,
});
export const ResumePage = z.object({
  items: z.array(Resume),
  next: z.number().nullable(),
  last_event_id: z.number(),
});
export const ProgressEvent = z.object({ id: z.uuid(), ...Progress });
export const Field = z.object({
  item: z.number(),
  kind: z.string(),
  name: z.string(),
  value: z.string(),
  page: z.number(),
  start: z.number(),
  end: z.number(),
});
export const Candidate = z.object({
  id: z.uuid(),
  job_id: z.uuid(),
  status: Status,
  reason: z.string().nullable(),
  needs_review: z.boolean(),
  checked: z.boolean(),
  experience_months: z.number().nullable(),
  experience_approximate: z.boolean(),
  blind_text: z.string().nullable(),
  fields: z.array(Field),
  flags: z.array(
    z.object({
      code: z.string(),
      message: z.string(),
      page: z.number().nullable(),
      detail: z.string().nullable(),
    }),
  ),
});

export const Confirmed = z.object({ hidden: z.number() });

export type Field = z.infer<typeof Field>;
export type Candidate = z.infer<typeof Candidate>;
export type Job = z.infer<typeof Job>;
export type Resume = z.infer<typeof Resume>;

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

const OFFLINE = "Cannot reach the server. Check your connection and try again.";
const Problem = z.object({ detail: z.string() });

export function problemText(body: unknown, status: number): string {
  const parsed = Problem.safeParse(body);
  return parsed.success ? parsed.data.detail : `Something went wrong (${status}). Try again.`;
}

let csrf = "";

export async function api<T>(path: string, schema: z.ZodType<T>, init: RequestInit = {}) {
  const headers = new Headers(init.headers);
  if (init.method) headers.set("X-CSRF-Token", csrf || (await me()).csrf_token);
  if (typeof init.body === "string") headers.set("Content-Type", "application/json");
  let response: Response;
  try {
    response = await fetch(`/api${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, OFFLINE);
  }
  const body: unknown = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, problemText(body, response.status));
  return schema.parse(body);
}

export async function me() {
  const result = await api("/auth/me", Me);
  csrf = result.csrf_token;
  return result;
}

export async function signIn(email: string, password: string) {
  const response = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  }).catch(() => {
    throw new ApiError(0, OFFLINE);
  });
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, problemText(body, response.status));
  csrf = Me.parse(body).csrf_token;
}

export async function signOut() {
  await api("/auth/logout", z.null(), { method: "POST" });
  csrf = "";
}

/** XMLHttpRequest, because fetch cannot report upload progress. */
export async function uploadResume(
  jobId: string,
  file: File,
  key: string,
  onProgress: (share: number) => void,
): Promise<Resume> {
  const token = csrf || (await me()).csrf_token;
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", `/api/jobs/${jobId}/resumes`);
    request.setRequestHeader("X-CSRF-Token", token);
    request.setRequestHeader("Idempotency-Key", key);
    request.setRequestHeader("X-Filename", encodeURIComponent(file.name));
    request.setRequestHeader("Content-Type", "application/octet-stream");
    request.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    request.onerror = () => reject(new ApiError(0, OFFLINE));
    request.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(request.responseText);
      } catch {
        // problemText copes with a missing body
      }
      const parsed = Resume.safeParse(body);
      if (request.status === 201 && parsed.success) resolve(parsed.data);
      else reject(new ApiError(request.status, problemText(body, request.status)));
    };
    request.send(file);
  });
}
