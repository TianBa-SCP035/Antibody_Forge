import { useAccessStore } from '@vben/stores';

import { ApiFetchError, fetchApiResource } from '#/api/errors';
import { handleUnauthorizedError } from '#/utils/auth-session';

// 只允许保存服务端确认过的响应对象，预览或页面生成的 Blob 不能直接落盘。
const encryptedFiles = new WeakSet<Blob>();

export function registerDownload(blob: Blob, drm: unknown) {
  if (drm === 'encrypted') encryptedFiles.add(blob);
}

function withAccessToken(init: RequestInit = {}): RequestInit {
  const headers = new Headers(init.headers);
  const token = useAccessStore().accessToken;
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  return { ...init, headers };
}

async function fetchWithSession(
  url: string,
  init: RequestInit = {},
  options: { allowJson?: boolean } = {},
) {
  try {
    return await fetchApiResource(url, withAccessToken(init), options);
  } catch (error) {
    if (error instanceof ApiFetchError && error.status === 401) {
      await handleUnauthorizedError({ response: { status: 401 } });
    }
    throw error;
  }
}

export async function fetchFileBlob(
  url: string,
  init: RequestInit = {},
): Promise<Blob> {
  const headers = new Headers(init.headers);
  headers.set('X-Vita-Preview', '1');
  return (await fetchWithSession(url, { ...init, headers })).blob();
}

export async function fetchFileJson<T>(
  url: string,
  init: RequestInit = {},
): Promise<T> {
  const response = await fetchWithSession(url, init, { allowJson: true });
  return response.json() as Promise<T>;
}

export function downloadBlob(blob: Blob, fileName: string) {
  if (!encryptedFiles.has(blob)) {
    throw new Error('未确认文件已加密，已停止下载，请联系管理员');
  }
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = objectUrl;
  link.download = fileName || 'download';
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(objectUrl);
}

export async function downloadFile(
  url: string,
  fileName: string,
  init: RequestInit = {},
) {
  const response = await fetchWithSession(url, init);
  const blob = await response.blob();
  registerDownload(blob, response.headers.get('X-Vita-DRM'));
  downloadBlob(blob, fileName);
}

export async function downloadGeneratedFile(blob: Blob, fileName: string) {
  const form = new FormData();
  form.append('file', blob, fileName);
  await downloadFile('/api/system/files/encrypt', fileName, {
    body: form,
    method: 'POST',
  });
}
