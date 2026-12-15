import type { Recordable, UserInfo } from '@vben/types';

import { nextTick, ref } from 'vue';
import { useRouter } from 'vue-router';

import { LOGIN_PATH } from '@vben/constants';
import { resetAllStores, useAccessStore, useUserStore } from '@vben/stores';

import { ElNotification } from 'element-plus';
import { defineStore } from 'pinia';

import {
  getAccessCodesApi,
  getUserInfoApi,
  loginApi,
  logoutApi,
  yunzhijiaLoginApi,
} from '#/api/core';
import { clearWorkbenchViewModes } from '#/components/workbench/viewMode';
import { RECENT_LOGIN_ACCOUNTS_KEY } from '#/constants/storageKeys';
import { $t } from '#/locales';
import { clearAllListFilters } from '#/utils/listFilterStorage';
import { routeAccessRoles } from '#/utils/molecularManage';
import {
  createAccessChecker,
  resolveUserStartPath,
} from '#/views/Home/home-data';

export const useAuthStore = defineStore('auth', () => {
  const accessStore = useAccessStore();
  const userStore = useUserStore();
  const router = useRouter();

  const loginLoading = ref(false);
  async function authLogin(
    params: Recordable<any>,
    onSuccess?: () => Promise<void> | void,
  ) {
    let userInfo: null | UserInfo = null;
    try {
      loginLoading.value = true;
      const { accessToken } = await loginApi(params);
      if (accessToken) {
        userInfo = await completeLogin(accessToken, onSuccess);
        saveRecentLoginAccount(String(params?.username || ''), userInfo);
      }
    } finally {
      loginLoading.value = false;
    }

    return {
      userInfo,
    };
  }

  async function authYunzhijiaLogin(ticket: string) {
    loginLoading.value = true;
    try {
      const { accessToken } = await yunzhijiaLoginApi(ticket);
      return await completeLogin(accessToken);
    } finally {
      loginLoading.value = false;
    }
  }

  async function completeLogin(
    accessToken: string,
    onSuccess?: () => Promise<void> | void,
  ) {
    accessStore.setAccessToken(accessToken);

    const [userInfo, accessCodes] = await Promise.all([
      fetchUserInfo(),
      getAccessCodesApi(),
    ]);

    userStore.setUserInfo(userInfo);
    accessStore.setAccessCodes(accessCodes);

    if (accessStore.loginExpired) {
      accessStore.setLoginExpired(false);
    } else {
      onSuccess
        ? await onSuccess?.()
        : await router.push(
            resolveUserStartPath(
              userInfo.homePath,
              createAccessChecker(routeAccessRoles(userInfo, accessCodes)),
            ),
          );
    }

    if (userInfo?.realName) {
      ElNotification({
        message: `${$t('authentication.loginSuccessDesc')}:${userInfo?.realName}`,
        title: $t('authentication.loginSuccess'),
        type: 'success',
      });
    }
    return userInfo;
  }

  async function logout(redirect: boolean = true) {
    try {
      await logoutApi();
    } catch {
      // 服务端退出失败也必须清理本地会话。
    }
    resetAllStores();
    accessStore.setLoginExpired(false);

    // 保留当前地址，重新登录后可返回原页面。
    // 列表卸载时会把当前筛选写回，所以等离开业务页后再清，避免下一个人看见。
    try {
      await router.replace({
        path: LOGIN_PATH,
        query: redirect
          ? {
              redirect: encodeURIComponent(router.currentRoute.value.fullPath),
            }
          : {},
      });
    } finally {
      await nextTick();
      clearAllListFilters();
      clearWorkbenchViewModes();
    }
  }

  async function fetchUserInfo() {
    const userInfo = await getUserInfoApi();
    userStore.setUserInfo(userInfo);
    return userInfo;
  }

  function $reset() {
    loginLoading.value = false;
  }

  function saveRecentLoginAccount(username: string, userInfo: null | UserInfo) {
    if (!username) return;
    const raw = localStorage.getItem(RECENT_LOGIN_ACCOUNTS_KEY);
    const accounts = raw ? JSON.parse(raw) : [];
    const nextAccount = {
      lastLoginAt: new Date().toISOString(),
      realName: userInfo?.realName || username,
      username,
    };
    const nextAccounts = [
      nextAccount,
      ...accounts.filter((item: any) => item?.username !== username),
    ].slice(0, 5);
    localStorage.setItem(RECENT_LOGIN_ACCOUNTS_KEY, JSON.stringify(nextAccounts));
  }

  return {
    $reset,
    authLogin,
    authYunzhijiaLogin,
    fetchUserInfo,
    loginLoading,
    logout,
  };
});
