import { useAccessStore } from '@vben/stores';

import { fetchMolecularMenuUnread, markMolecularMenuRead } from '#/api/molecularMenuUnread';
import { createLatestRequest } from '#/utils/latestRequest';

import { paintUnread, unreadKey } from './molecular-badges';

const requests = createLatestRequest();
const lastFetch = new WeakMap<object, number>();
const fetching = new WeakSet<object>();

export async function syncMolecularMenuUnread(path: string) {
  const accessStore = useAccessStore();
  if (!accessStore.accessToken || !accessStore.isAccessChecked) {
    requests.cancel();
    return;
  }

  const menus = accessStore.accessMenus;
  const key = unreadKey(path);
  // 两个接口都返回全部可见角标，只合并仍在进行的请求。
  if (fetching.has(menus)) return;
  if (!key && Date.now() - (lastFetch.get(menus) ?? 0) < 20_000) return;

  const isLatest = requests.begin();
  fetching.add(menus);
  try {
    const counts = key
      ? await markMolecularMenuRead(key)
      : await fetchMolecularMenuUnread();
    if (!isLatest() || accessStore.accessMenus !== menus || !accessStore.isAccessChecked) return;
    lastFetch.set(menus, Date.now());
    paintUnread(menus, counts || {});
  } catch {
    // 角标拿不到不影响进页面。
  } finally {
    fetching.delete(menus);
  }
}
