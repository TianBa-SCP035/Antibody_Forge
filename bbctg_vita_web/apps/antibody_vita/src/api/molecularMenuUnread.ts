import { requestClient, skipGlobalErrorHandler } from '#/api/request';

export type MenuUnreadCounts = Record<string, number>;

export function fetchMolecularMenuUnread() {
  return requestClient.post<MenuUnreadCounts>(
    '/molecular-cell/menu-unread/list',
    {},
    skipGlobalErrorHandler,
  );
}

export function markMolecularMenuRead(module: string) {
  return requestClient.post<MenuUnreadCounts>(
    '/molecular-cell/menu-unread/view',
    { module },
    skipGlobalErrorHandler,
  );
}
