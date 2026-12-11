import { getToken, formatToken } from "@/utils/auth";
import { useUserStoreHook } from "@/store/modules/user";

export interface ServerSentEvent {
  id: string;
  event: string;
  data: string;
}

interface PostSSEOptions {
  signal: AbortSignal;
  onEvent: (event: ServerSentEvent) => void | Promise<void>;
}

async function refreshAccessToken(): Promise<string> {
  const token = getToken();
  if (!token?.refreshToken) {
    throw new Error("登录状态已失效，请重新登录");
  }
  const response = await useUserStoreHook().handRefreshToken({
    refreshToken: token.refreshToken
  });
  return response.data.accessToken;
}

async function getValidAccessToken(): Promise<string> {
  const token = getToken();
  if (!token?.accessToken) {
    throw new Error("请先登录");
  }
  return token.expires <= Date.now() ? refreshAccessToken() : token.accessToken;
}

async function getResponseError(response: Response): Promise<Error> {
  try {
    const result = await response.json();
    const message =
      typeof result?.message === "string"
        ? result.message
        : typeof result?.detail === "string"
          ? result.detail
          : `请求失败（${response.status}）`;
    return new Error(message);
  } catch {
    return new Error(`请求失败（${response.status}）`);
  }
}

async function consumeSSE(
  body: ReadableStream<Uint8Array>,
  onEvent: PostSSEOptions["onEvent"]
): Promise<void> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let event = "";
  let id = "";
  let dataLines: string[] = [];

  const dispatch = async () => {
    if (dataLines.length > 0) {
      await onEvent({
        id,
        event: event || "message",
        data: dataLines.join("\n")
      });
    }
    event = "";
    id = "";
    dataLines = [];
  };

  const processLine = async (line: string) => {
    if (line === "") {
      await dispatch();
      return;
    }
    if (line.startsWith(":")) return;
    const colonIndex = line.indexOf(":");
    const field = colonIndex === -1 ? line : line.slice(0, colonIndex);
    let value = colonIndex === -1 ? "" : line.slice(colonIndex + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") event = value;
    if (field === "id" && !value.includes("\0")) id = value;
    if (field === "data") dataLines.push(value);
  };

  const drain = async (final = false) => {
    while (true) {
      const match = /[\r\n]/.exec(buffer);
      if (!match) break;
      const index = match.index;
      if (buffer[index] === "\r" && index === buffer.length - 1 && !final) {
        break;
      }
      const line = buffer.slice(0, index);
      const separatorLength =
        buffer[index] === "\r" && buffer[index + 1] === "\n" ? 2 : 1;
      buffer = buffer.slice(index + separatorLength);
      await processLine(line);
    }
    if (final && buffer) {
      await processLine(buffer);
      buffer = "";
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    await drain();
  }
  buffer += decoder.decode();
  await drain(true);
  await dispatch();
}

/** POST + Bearer 的 SSE 请求；仅在响应头返回 401 时刷新并重试一次。 */
export async function postSSE(
  url: string,
  body: object,
  options: PostSSEOptions
): Promise<void> {
  const send = (accessToken: string) =>
    fetch(url, {
      method: "POST",
      headers: {
        Accept: "text/event-stream",
        "Content-Type": "application/json",
        Authorization: formatToken(accessToken)
      },
      body: JSON.stringify(body),
      credentials: "same-origin",
      signal: options.signal
    });

  let accessToken = await getValidAccessToken();
  let response = await send(accessToken);
  if (response.status === 401 && !options.signal.aborted) {
    accessToken = await refreshAccessToken();
    response = await send(accessToken);
  }
  if (!response.ok) throw await getResponseError(response);
  if (!response.body) throw new Error("当前浏览器不支持流式响应");
  await consumeSSE(response.body, options.onEvent);
}
