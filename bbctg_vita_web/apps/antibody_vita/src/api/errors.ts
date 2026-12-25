import { ElMessage, ElMessageBox } from 'element-plus';

import { isUnauthorizedError } from '#/utils/auth-session';

export type MessageLevel = 'error' | 'warning';

export type OperationMessages = {
  default?: string;
  timeout?: string;
  forbidden?: string;
  notFound?: string;
  network?: string;
  errorCodes?: Record<string, { level?: MessageLevel; message: string }>;
};

export type ExtractedApiError = {
  backendMessage?: string;
  businessCode?: number;
  errorCode?: string;
  httpStatus?: number;
  isNetworkError: boolean;
  isTimeout: boolean;
};

function readBody(err: unknown): Record<string, unknown> {
  const e = err as {
    code?: unknown;
    data?: unknown;
    message?: unknown;
    response?: { data?: unknown };
  };
  const candidates = [e?.response?.data, e?.data, err instanceof ApiFetchError ? err.body : null, err];
  for (const candidate of candidates) {
    if (candidate && typeof candidate === 'object') {
      return candidate as Record<string, unknown>;
    }
  }
  return {};
}

export function extractApiError(err: unknown): ExtractedApiError {
  const e = err as {
    code?: string;
    message?: string;
    response?: { status?: number; data?: unknown };
    status?: number;
  };
  const body = readBody(err);
  const httpStatus = e?.response?.status ?? e?.status;
  const backendMessage =
    (typeof body.message === 'string' && body.message) ||
    (typeof body.detail === 'string' && body.detail) ||
    (typeof body.error === 'string' && body.error) ||
    undefined;
  const isTimeout =
    e?.code === 'ECONNABORTED' ||
    httpStatus === 408 ||
    /timeout/i.test(String(e?.message ?? ''));
  const isNetworkError =
    !httpStatus &&
    (e?.code === 'ERR_NETWORK' ||
      (typeof navigator !== 'undefined' && navigator.onLine === false) ||
      /network error|failed to fetch|load failed/i.test(String(e?.message ?? '')));

  return {
    backendMessage,
    businessCode: typeof body.code === 'number' ? body.code : undefined,
    errorCode:
      (typeof body.errorCode === 'string' && body.errorCode) ||
      (typeof body.error_code === 'string' && body.error_code) ||
      undefined,
    httpStatus,
    isNetworkError,
    isTimeout,
  };
}

function matchErrorCodeMessage(
  errorCode: string | undefined,
  errorCodes: OperationMessages['errorCodes'],
): { level: MessageLevel; message: string } | null {
  if (!errorCode || !errorCodes?.[errorCode]) {
    return null;
  }
  const item = errorCodes[errorCode];
  return { level: item.level ?? 'error', message: item.message };
}

export function resolveUserMessage(
  err: unknown,
  opts?: { fallback?: string; messages?: OperationMessages },
): { level: MessageLevel; message: string } {
  const extracted = extractApiError(err);
  const messages = opts?.messages;

  if (extracted.errorCode === 'drm_download_failed' && extracted.backendMessage) {
    return { level: 'error', message: extracted.backendMessage };
  }

  const errorCodeHit = matchErrorCodeMessage(
    extracted.errorCode,
    messages?.errorCodes,
  );
  if (errorCodeHit) {
    return errorCodeHit;
  }

  if (extracted.isTimeout && messages?.timeout) {
    return { level: 'error', message: messages.timeout };
  }
  if (extracted.isNetworkError && messages?.network) {
    return { level: 'error', message: messages.network };
  }
  if (extracted.httpStatus === 403 && messages?.forbidden) {
    return { level: 'error', message: messages.forbidden };
  }
  if (extracted.httpStatus === 404 && messages?.notFound) {
    return { level: 'error', message: messages.notFound };
  }

  if (extracted.isTimeout) {
    return { level: 'error', message: '请求超时，请稍后再试' };
  }
  if (extracted.isNetworkError) {
    return { level: 'error', message: '网络异常，请检查连接' };
  }
  // 仅展示后端统一响应体中带数字 code 的 403/404 文案；不展示框架默认的 {"detail": "Not Found"}。
  if (
    (extracted.httpStatus === 403 || extracted.httpStatus === 404) &&
    extracted.businessCode !== undefined &&
    extracted.backendMessage
  ) {
    return { level: 'error', message: extracted.backendMessage };
  }
  if (extracted.httpStatus === 403) {
    return { level: 'error', message: '没有权限执行此操作' };
  }
  if (extracted.httpStatus === 404) {
    return { level: 'error', message: '请求的资源不存在' };
  }
  if (extracted.httpStatus && extracted.httpStatus >= 500) {
    return { level: 'error', message: '服务器异常，请联系管理员' };
  }

  if (extracted.backendMessage) {
    return { level: 'error', message: extracted.backendMessage };
  }

  if (messages?.default) {
    return { level: 'error', message: messages.default };
  }

  return {
    level: 'error',
    message: opts?.fallback ?? '操作失败，请重试',
  };
}

const handledErrorObjects = new WeakSet<object>();
const recentToastMap = new Map<string, number>();
const MESSAGE_DEDUP_MS = 2500;
const NETWORK_COOLDOWN_MS = 4000;

function showDedupedToast(
  level: MessageLevel,
  message: string,
  extracted: ExtractedApiError,
) {
  const now = Date.now();
  const isNetOrTimeout =
    extracted.isNetworkError ||
    extracted.isTimeout ||
    (typeof navigator !== 'undefined' && navigator.onLine === false);
  const cooldownKey = isNetOrTimeout ? '__NETWORK_OR_TIMEOUT__' : `${level}:${message}`;
  const cooldownMs = isNetOrTimeout ? NETWORK_COOLDOWN_MS : MESSAGE_DEDUP_MS;
  const lastAt = recentToastMap.get(cooldownKey) ?? 0;
  if (now - lastAt < cooldownMs) {
    return;
  }
  recentToastMap.set(cooldownKey, now);
  if (recentToastMap.size > 50) {
    for (const [k, t] of recentToastMap) {
      if (now - t > NETWORK_COOLDOWN_MS) recentToastMap.delete(k);
    }
  }
  const finalMessage =
    extracted.isNetworkError || (typeof navigator !== 'undefined' && navigator.onLine === false)
      ? '网络异常，请检查网络连接'
      : message;
  ElMessage({
    type: level,
    message: finalMessage,
    grouping: true,
  });
}

export function toastApiError(err: unknown, vbenFallbackMsg = '') {
  if (isUnauthorizedError(err)) {
    return;
  }
  if (err && typeof err === 'object' && handledErrorObjects.has(err)) {
    return;
  }
  // 延后一个宏任务，等待业务 catch 通过 notifyApiError 标记 handled 后再决定是否弹全局提示。
  setTimeout(() => {
    if (err && typeof err === 'object') {
      if (handledErrorObjects.has(err)) return;
      handledErrorObjects.add(err);
    }
    const extracted = extractApiError(err);
    if ((extracted.errorCode === 'phage_code_duplicate' || extracted.errorCode === 'phage_code_mismatch') && extracted.backendMessage) {
      void ElMessageBox.alert(extracted.backendMessage, extracted.errorCode === 'phage_code_mismatch' ? '噬菌体实验号不一致' : '噬菌体实验号重复', {
        type: 'warning',
        confirmButtonText: '知道了',
      }).catch(() => {});
      return;
    }
    const { message } = resolveUserMessage(err, { fallback: vbenFallbackMsg });
    showDedupedToast('error', message, extracted);
  }, 0);
}

export function notifyApiError(
  err: unknown,
  opts?: {
    fallback?: string;
    level?: MessageLevel;
    messages?: OperationMessages;
  },
) {
  if (isUnauthorizedError(err)) {
    return;
  }
  if (err && typeof err === 'object') {
    handledErrorObjects.add(err);
  }
  const extracted = extractApiError(err);
  if (extracted.errorCode === 'plate_duplicate' && extracted.backendMessage) {
    void ElMessageBox.alert(extracted.backendMessage, '板号重复', {
      type: 'warning',
      confirmButtonText: '知道了',
    }).catch(() => {});
    return;
  }
  if ((extracted.errorCode === 'phage_code_duplicate' || extracted.errorCode === 'phage_code_mismatch') && extracted.backendMessage) {
    void ElMessageBox.alert(extracted.backendMessage, extracted.errorCode === 'phage_code_mismatch' ? '噬菌体实验号不一致' : '噬菌体实验号重复', {
      type: 'warning',
      confirmButtonText: '知道了',
    }).catch(() => {});
    return;
  }
  const resolved = resolveUserMessage(err, opts);
  const level = opts?.level ?? resolved.level;
  showDedupedToast(level, resolved.message, extracted);
}

export class ApiFetchError extends Error {
  readonly body?: unknown;
  readonly status?: number;

  constructor(message: string, status?: number, body?: unknown) {
    super(message);
    this.name = 'ApiFetchError';
    this.status = status;
    this.body = body;
  }
}

function resourceErrorMessage(body: unknown, fallback: string): string {
  return extractApiError(body).backendMessage ?? fallback;
}

export async function fetchApiResource(
  url: string,
  init?: RequestInit,
  options: { allowJson?: boolean } = {},
): Promise<Response> {
  const response = await fetch(url, init);
  const contentType = response.headers.get('content-type') ?? '';

  if (response.ok) {
    if (contentType.includes('application/json') && !options.allowJson) {
      let body: unknown;
      try {
        body = await response.json();
      } catch {
        body = null;
      }
      const message = resourceErrorMessage(body, '下载失败');
      throw new ApiFetchError(message, response.status, body);
    }
    return response;
  }

  let body: unknown;
  try {
    body = JSON.parse(await response.text());
  } catch {
    body = null;
  }
  const message = resourceErrorMessage(body, `HTTP ${response.status}`);
  throw new ApiFetchError(message, response.status, body);
}
