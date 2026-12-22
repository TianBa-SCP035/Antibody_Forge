<script setup lang="ts">
import type {
  SystemOperationLog,
  SystemOperationLogQuery,
  SystemPermission,
  SystemPermissionBundle,
  SystemRole,
  SystemRoleOption,
  SystemUser,
  SystemUserPermissionOverrides,
} from '#/api';

import { computed, onMounted, reactive, ref, watch } from 'vue';

import { useAccessStore, useUserStore } from '@vben/stores';

import { ArrowDown, ArrowUp } from '@element-plus/icons-vue';

import {
  ElAlert,
  ElAutocomplete,
  ElButton,
  ElCard,
  ElCheckbox,
  ElCheckboxGroup,
  ElCollapse,
  ElCollapseItem,
  ElCol,
  ElDatePicker,
  ElDialog,
  ElEmpty,
  ElForm,
  ElFormItem,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElPagination,
  ElRadioButton,
  ElRadioGroup,
  ElRow,
  ElSelect,
  ElSpace,
  ElSwitch,
  ElTabPane,
  ElTable,
  ElTableColumn,
  ElTabs,
  ElTag,
} from 'element-plus';

import {
  batchUpdateSystemUserRolesApi,
  deleteSystemPermissionBundleApi,
  deleteSystemRoleApi,
  deleteSystemUserApi,
  getSystemOperationLogsByQueryApi,
  getSystemOperationLogDetailApi,
  getSystemPermissionBundlesApi,
  getSystemPermissionsApi,
  getSystemRolesApi,
  getSystemUserPermissionOverridesApi,
  getSystemUserSuggestionsApi,
  getSystemUsersApi,
  reorderSystemPermissionBundlesApi,
  reorderSystemRolesApi,
  resetSystemUserPasswordApi,
  saveSystemPermissionBundleApi,
  saveSystemRoleApi,
  saveSystemUserApi,
  saveSystemUserPermissionOverridesApi,
} from '#/api';
import { notifyApiError, resolveUserMessage } from '#/api/errors';
import { skipGlobalErrorHandler } from '#/api/request';
import ListFilterSelect from '#/components/ListFilterSelect.vue';
import { createLatestRequest } from '#/utils/latestRequest';
import { useStaleTabRefresh } from '#/utils/staleTabRefresh';
import { SYSTEM_ERRORS } from './errors';

defineOptions({ name: 'SystemUserPermission' });

const accessStore = useAccessStore();
const userStore = useUserStore();

const activeTab = ref('users');
const loading = ref(false);
const logLoading = ref(false);
const saving = ref(false);
const errorMessage = ref('');
const userKeyword = ref('');
const userDialogVisible = ref(false);
const passwordDialogVisible = ref(false);
const roleDialogVisible = ref(false);
const bundleDialogVisible = ref(false);
const reordering = ref(false);
const roleKeyword = ref('');
const bundleKeyword = ref('');
const bundleModuleFilter = ref<string | string[]>('');
const permissionCatalogKeyword = ref('');
const permissionCatalogModuleFilter = ref<string | string[]>('');
const permissionCatalogOpen = ref<string[]>([]);
const bundlePermissionKeyword = ref('');
const bundlePermissionOpen = ref<string[]>([]);
const bundleViewFilter = ref<'all' | 'selected'>('all');
const roleBundleKeyword = ref('');
const roleBundleViewFilter = ref<'all' | 'selected'>('all');
const overridePermissionKeyword = ref('');
const overrideViewFilter = ref<'all' | 'effective' | 'overridden'>('all');
const overridePermissionOpen = ref<string[]>([]);
const fallbackRoleOptions = ref<SystemRoleOption[]>([]);
const batchRoleDialogVisible = ref(false);
const overrideDialogVisible = ref(false);
const logDetailVisible = ref(false);
const logDetailLoading = ref(false);
const overrideLoading = ref(false);
const selectedOverrideUser = ref<SystemUser | null>(null);
const selectedPasswordUser = ref<SystemUser | null>(null);
const selectedLog = ref<SystemOperationLog | null>(null);
const expandedAuditEntities = ref<Set<number>>(new Set());
const AUDIT_CHANGE_PREVIEW = 40;
const userOverrideData = ref<SystemUserPermissionOverrides | null>(null);

const logQuery = reactive<SystemOperationLogQuery>({
  action: '',
  change: '',
  error_message: '',
  operator: '',
  page: 1,
  page_size: 50,
  result: '',
  source: '',
  target: '',
});
const logTargetType = ref<string | string[]>('');
const logDateRange = ref<string[]>([]);
const userQuery = reactive({
  page: 1,
  page_size: 50,
});
const logTotal = ref(0);
const userTotal = ref(0);
const activeUserTotal = ref(0);

const users = ref<SystemUser[]>([]);
const roles = ref<SystemRole[]>([]);
const permissions = ref<SystemPermission[]>([]);
const permissionBundles = ref<SystemPermissionBundle[]>([]);
const logs = ref<SystemOperationLog[]>([]);
const selectedUserRows = ref<SystemUser[]>([]);
const departmentOptions = ref<string[]>([]);
const groupOptions = ref<string[]>([]);

const userFilters = reactive<{
  department: string | string[];
  employment_status: string | string[];
  gender: string | string[];
  group_name: string | string[];
  status: string | string[];
}>({
  department: '',
  employment_status: '',
  gender: '',
  group_name: '',
  status: '',
});

/** 任一已绑定角色的名称包含「管理员」。 */
const systemAdminRoleFilter = ref<'' | 'no' | 'yes' | Array<'no' | 'yes'>>('');
/** 存在任意一条个人权限覆盖。 */
const permissionOverrideFilter = ref<'' | 'no' | 'yes' | Array<'no' | 'yes'>>('');
const userRoleFilter = ref<'' | 'all' | number | Array<'all' | number>>('');

const userForm = reactive<SystemUser & { password?: string }>({
  username: '',
  display_name: '',
  openid: '',
  job_no: '',
  department: '',
  group_name: '',
  position_title: '',
  gender: '',
  profile_signature: '',
  employment_status: 'active',
  email: '',
  mobile: '',
  status: 'active',
  is_superuser: false,
  role_ids: [],
});

const roleForm = reactive<SystemRole>({
  code: '',
  name: '',
  description: '',
  status: 'active',
  sort_order: 0,
  bundle_codes: [],
});

const bundleForm = reactive<SystemPermissionBundle>({
  code: '',
  name: '',
  module: 'serum',
  description: '',
  status: 'active',
  sort_order: 0,
  permission_codes: [],
});

const overrideForm = reactive({
  allow_codes: [] as string[],
  deny_codes: [] as string[],
  reason: '',
});

const batchRoleForm = reactive({
  mode: 'replace' as 'append' | 'replace',
  role_ids: [] as number[],
});

const userPasswordForm = reactive({
  new_password: '',
});

const rolesWithId = computed<SystemRoleOption[]>(() => {
  const fromRoles = roles.value.filter((role) => typeof role.id === 'number') as Array<
    SystemRole & { id: number }
  >;
  if (fromRoles.length > 0) {
    return fromRoles;
  }
  return fallbackRoleOptions.value;
});

const roleOptionMap = computed(() => {
  return new Map(rolesWithId.value.map((role) => [role.id, role]));
});

const roleNameMap = computed(() => {
  return new Map(rolesWithId.value.map((role) => [role.id, role.name]));
});

const permissionBundleMap = computed(() => {
  return new Map(permissionBundles.value.map((bundle) => [bundle.code, bundle]));
});

const permissionMap = computed(() => {
  return new Map(permissions.value.map((permission) => [permission.code, permission]));
});

const currentAccessCodes = computed(() => {
  const userInfo = userStore.userInfo as any;
  return new Set<string>([
    ...accessStore.accessCodes,
    ...((userInfo?.accessCodes as string[] | undefined) || []),
    ...((userInfo?.permissions as string[] | undefined) || []),
  ]);
});

const isCurrentSuperuser = computed(() => {
  return Boolean((userStore.userInfo as any)?.isSuperuser);
});

const canManageUsers = computed(() => hasSystemAccess('system.user.manage'));
const canManageRoles = computed(() => hasSystemAccess('system.role.manage'));
const canManagePermissions = computed(() => hasSystemAccess('system.permission.manage'));
const canViewLogs = computed(() => hasSystemAccess('system.operation_log.view'));
const canManageSuperuser = computed(() => isCurrentSuperuser.value);

function canManageAccount(user: SystemUser) {
  return !user.is_superuser || canManageSuperuser.value;
}

const visibleTabs = computed(() => [
  ...(canManageUsers.value ? ['users'] : []),
  ...(canManageRoles.value ? ['roles'] : []),
  ...(canManagePermissions.value ? ['bundles', 'permissions'] : []),
  ...(canViewLogs.value ? ['logs'] : []),
]);

const activeUsersCount = computed(() => {
  return activeUserTotal.value;
});

const activeRolesCount = computed(() => {
  return roles.value.filter((role) => role.status === 'active').length;
});

const activePermissionBundlesCount = computed(() => {
  return permissionBundles.value.filter((bundle) => bundle.status === 'active').length;
});

const usersForTable = computed(() => {
  return users.value.map((user) => {
    const isAdminRole = userRoleNameHasAdmin(user.role_ids);
    const adminIdentity = user.is_superuser
      ? 'superuser'
      : isAdminRole
        ? 'admin_role'
        : '';
    return {
      ...user,
      job_no_text: user.job_no || '-',
      employment_status_text: formatEmploymentStatus(user.employment_status),
      gender_text: formatGender(user.gender),
      org_summary: [user.department, user.group_name].filter(Boolean).join(' / ') || '-',
      role_names: formatRoleNames(user.role_ids) || '-',
      override_count: Number(user.override_count) || 0,
      admin_identity: adminIdentity,
      admin_identity_text:
        adminIdentity === 'superuser' ? '超管' : adminIdentity === 'admin_role' ? '管理员' : '-',
    };
  });
});

const bundleRoleNamesMap = computed(() => {
  const map = new Map<string, string[]>();
  for (const role of roles.value) {
    for (const bundleCode of role.bundle_codes || []) {
      const list = map.get(bundleCode) || [];
      list.push(role.name);
      map.set(bundleCode, list);
    }
  }
  return map;
});

const permissionBundleRefCountMap = computed(() => {
  const map = new Map<string, number>();
  for (const bundle of permissionBundles.value) {
    if (bundle.status !== 'active') continue;
    for (const code of bundle.permission_codes || []) {
      map.set(code, (map.get(code) || 0) + 1);
    }
  }
  return map;
});

const isRoleFiltered = computed(() => Boolean(roleKeyword.value.trim()));

const rolesForTable = computed(() => {
  const keyword = roleKeyword.value.trim().toLowerCase();
  const mapped = roles.value.map((role) => {
    const bundleList = (role.bundle_codes || []).map(
      (code) => permissionBundleMap.value.get(code)?.name || code,
    );
    const bundleNames = bundleList.length ? bundleList.join('、') : '-';
    const computedPermCount = permissionBundles.value.length
      ? getEffectiveRolePermissionCodes(role).length
      : (role.permission_count ?? 0);
    return {
      ...role,
      bundle_list: bundleList,
      bundle_names: bundleNames,
      permission_count: computedPermCount,
      user_count: role.user_count ?? 0,
    };
  });
  if (!keyword) return mapped;
  return mapped.filter((role) =>
    `${role.name} ${role.code} ${role.description || ''} ${role.bundle_names}`
      .toLowerCase()
      .includes(keyword),
  );
});

function normalizeMultiTerms(value: string | string[]) {
  return (Array.isArray(value) ? value : [value])
    .map((item) => String(item || '').trim())
    .filter(Boolean);
}

const isBundleFiltered = computed(() => {
  return (
    Boolean(bundleKeyword.value.trim()) ||
    normalizeMultiTerms(bundleModuleFilter.value).length > 0
  );
});

const bundlesForTable = computed(() => {
  const keyword = bundleKeyword.value.trim().toLowerCase();
  const moduleTerms = new Set(normalizeMultiTerms(bundleModuleFilter.value));
  return permissionBundles.value
    .map((bundle) => {
      const roleNames = bundleRoleNamesMap.value.get(bundle.code) || [];
      return {
        ...bundle,
        module_name: getPermissionModuleName(bundle.module),
        permission_count: bundle.permission_codes.length,
        role_list: roleNames,
        role_names: roleNames.length ? roleNames.join('、') : '-',
        status_text: bundle.status === 'active' ? '启用' : '禁用',
      };
    })
    .filter((bundle) => {
      if (moduleTerms.size > 0 && !moduleTerms.has(bundle.module)) {
        return false;
      }
      if (!keyword) return true;
      return `${bundle.name} ${bundle.code} ${bundle.description || ''} ${bundle.module_name} ${bundle.role_names}`
        .toLowerCase()
        .includes(keyword);
    });
});

const permissionsForTable = computed(() => {
  return permissions.value.map((permission) => ({
    ...permission,
    module_name: getPermissionModuleName(permission.module || permission.code),
    type_name: getPermissionTypeName(permission.type),
    resource_name: permission.resource_label || permission.resource || '-',
    action_name: permission.action || '-',
    owner_page_name: getPermissionOwnerPageName(permission),
    route_path_text: permission.route_path || '-',
    ui_key_text: permission.ui_key || '-',
    bundle_count: permissionBundleRefCountMap.value.get(permission.code) || 0,
  }));
});

const PERMISSION_MODULE_ORDER = [
  'common',
  'atlas',
  'serum',
  'discovery',
  'molecular',
  'mega',
  'cell_line',
  'system',
];

const BUNDLE_MODULE_OPTIONS = [
  { label: '公共基础', value: 'common' },
  { label: '千鼠万抗', value: 'atlas' },
  { label: '小鼠免疫', value: 'serum' },
  { label: '抗体发现', value: 'discovery' },
  { label: '分子与细胞', value: 'molecular' },
  { label: '镁伽自动化', value: 'mega' },
  { label: '细胞系构建', value: 'cell_line' },
  { label: '系统管理', value: 'system' },
];

type PermissionModuleGroup<T extends { code: string }> = {
  code: string;
  name: string;
  count: number;
  pages: { name: string; items: T[] }[];
};

function permissionModuleCode(permission: { module?: string; code: string }) {
  return permission.module || permission.code.split('.')[0] || 'other';
}

function groupPermissionsByModule<
  T extends { module?: string; code: string; owner_page_name: string },
>(items: T[]): PermissionModuleGroup<T>[] {
  const modules = new Map<string, Map<string, T[]>>();
  for (const permission of items) {
    const moduleCode = permissionModuleCode(permission);
    const pages = modules.get(moduleCode) || new Map<string, T[]>();
    const list = pages.get(permission.owner_page_name) || [];
    list.push(permission);
    pages.set(permission.owner_page_name, list);
    modules.set(moduleCode, pages);
  }
  const codes = [...modules.keys()].sort((left, right) => {
    const leftIndex = PERMISSION_MODULE_ORDER.indexOf(left);
    const rightIndex = PERMISSION_MODULE_ORDER.indexOf(right);
    return (leftIndex === -1 ? 99 : leftIndex) - (rightIndex === -1 ? 99 : rightIndex);
  });
  return codes.map((code) => {
    const pages = [...(modules.get(code)?.entries() || [])].map(([name, pageItems]) => ({
      name,
      items: pageItems,
    }));
    return {
      code,
      name: getPermissionModuleName(code),
      pages,
      count: pages.reduce((total, page) => total + page.items.length, 0),
    };
  });
}

function filterPermissions<
  T extends { name?: string; code: string; type_name?: string; owner_page_name?: string },
>(items: T[], keyword: string) {
  const text = keyword.trim().toLowerCase();
  if (!text) return items;
  return items.filter((item) =>
    `${item.name || ''} ${item.code} ${item.type_name || ''} ${item.owner_page_name || ''}`
      .toLowerCase()
      .includes(text),
  );
}

function selectedPermissionCount(group: PermissionModuleGroup<{ code: string }>, codes: string[]) {
  const selected = new Set(codes);
  return group.pages.reduce(
    (total, page) => total + page.items.filter((item) => selected.has(item.code)).length,
    0,
  );
}

const permissionModuleGroups = computed(() => {
  const moduleTerms = new Set(normalizeMultiTerms(permissionCatalogModuleFilter.value));
  const filteredByModule = moduleTerms.size
    ? permissionsForTable.value.filter((item) => moduleTerms.has(permissionModuleCode(item)))
    : permissionsForTable.value;
  return groupPermissionsByModule(filterPermissions(filteredByModule, permissionCatalogKeyword.value));
});

const bundlePermissionGroups = computed(() => {
  const selectedSet = new Set(bundleForm.permission_codes || []);
  const source =
    bundleViewFilter.value === 'selected'
      ? permissionsForTable.value.filter((item) => selectedSet.has(item.code))
      : permissionsForTable.value;
  return groupPermissionsByModule(filterPermissions(source, bundlePermissionKeyword.value));
});

const groupedPermissionBundles = computed(() => {
  const groups = new Map<string, SystemPermissionBundle[]>();
  for (const bundle of permissionBundles.value) {
    const list = groups.get(bundle.module) || [];
    list.push(bundle);
    groups.set(bundle.module, list);
  }
  const sortedCodes = [...groups.keys()].sort((left, right) => {
    const leftIndex = PERMISSION_MODULE_ORDER.indexOf(left);
    const rightIndex = PERMISSION_MODULE_ORDER.indexOf(right);
    return (leftIndex === -1 ? 99 : leftIndex) - (rightIndex === -1 ? 99 : rightIndex);
  });
  return sortedCodes.map((code) => ({
    code,
    name: getPermissionModuleName(code),
    items: groups.get(code) || [],
  }));
});

const filteredGroupedPermissionBundles = computed(() => {
  const selectedSet = new Set(roleForm.bundle_codes || []);
  const keyword = roleBundleKeyword.value.trim().toLowerCase();
  return groupedPermissionBundles.value
    .map((group) => {
      const items = group.items.filter((bundle) => {
        if (roleBundleViewFilter.value === 'selected' && !selectedSet.has(bundle.code)) {
          return false;
        }
        if (!keyword) return true;
        return [bundle.name, bundle.code, bundle.description, group.name]
          .filter(Boolean)
          .some((field) => String(field).toLowerCase().includes(keyword));
      });
      return {
        ...group,
        items,
        selectedCount: group.items.filter((bundle) => selectedSet.has(bundle.code)).length,
        totalCount: group.items.length,
      };
    })
    .filter((group) => group.items.length > 0);
});

const existingOverrideReasonMap = computed(() => {
  return new Map(
    (userOverrideData.value?.overrides || []).map((item) => [
      item.permission_code,
      item.reason || '',
    ]),
  );
});

const hasDistinctOverrideReasons = computed(() => {
  const reasons = new Set(
    (userOverrideData.value?.overrides || [])
      .map((item) => (item.reason || '').trim())
      .filter(Boolean),
  );
  return reasons.size > 1;
});

const overridePermissionRows = computed(() => {
  const rolePermissions = new Set(userOverrideData.value?.role_permissions || []);
  const allowCodes = new Set(overrideForm.allow_codes);
  const denyCodes = new Set(overrideForm.deny_codes);
  const effectivePermissions = new Set([...rolePermissions, ...allowCodes]);
  for (const code of denyCodes) {
    effectivePermissions.delete(code);
  }
  return permissionsForTable.value.map((permission) => ({
    ...permission,
    from_role: rolePermissions.has(permission.code),
    is_allowed: allowCodes.has(permission.code),
    is_denied: denyCodes.has(permission.code),
    is_effective: effectivePermissions.has(permission.code),
    override_reason: existingOverrideReasonMap.value.get(permission.code) || '',
  }));
});

const overrideEffectiveCount = computed(() => {
  return overridePermissionRows.value.filter((row) => row.is_effective).length;
});

const overridePermissionGroups = computed(() => {
  const mode = overrideViewFilter.value;
  const rowsByMode = overridePermissionRows.value.filter((row) => {
    if (mode === 'overridden') return row.is_allowed || row.is_denied;
    if (mode === 'effective') return row.is_effective;
    return true;
  });
  return groupPermissionsByModule(
    filterPermissions(rowsByMode, overridePermissionKeyword.value),
  );
});

function formatRoleNames(roleIds?: number[]) {
  return (roleIds || [])
    .map((roleId) => roleNameMap.value.get(roleId))
    .filter(Boolean)
    .join('、');
}

/** 角色编码以 _admin 结尾或名称含「管理员」视为管理类角色，仅用于列表展示与筛选。 */
function userRoleNameHasAdmin(roleIds?: number[]) {
  for (const roleId of roleIds || []) {
    const role = roleOptionMap.value.get(roleId);
    if (!role) continue;
    if (role.code.endsWith('_admin') || role.name.includes('管理员')) {
      return true;
    }
  }
  return false;
}

function getEffectiveRolePermissionCodes(role: SystemRole) {
  const result = new Set<string>();
  for (const bundleCode of role.bundle_codes || []) {
    const bundle = permissionBundleMap.value.get(bundleCode);
    if (!bundle || bundle.status !== 'active') continue;
    for (const permissionCode of bundle.permission_codes || []) {
      if (permissionMap.value.has(permissionCode)) {
        result.add(permissionCode);
      }
    }
  }
  return [...result];
}

function hasSystemAccess(code: string) {
  return (
    isCurrentSuperuser.value ||
    currentAccessCodes.value.has(code)
  );
}

function ensureActiveTab() {
  if (!visibleTabs.value.includes(activeTab.value)) {
    activeTab.value = visibleTabs.value[0] || '';
  }
}

function getPermissionModuleName(value: string) {
  const moduleCode = value.includes('.') ? value.split('.')[0] || '' : value;
  const map: Record<string, string> = {
    common: '公共基础',
    atlas: '千鼠万抗',
    serum: '小鼠免疫',
    discovery: '抗体发现',
    molecular: '分子与细胞',
    mega: '镁伽自动化',
    cell_line: '细胞系构建',
    system: '系统管理',
  };
  return map[moduleCode] || moduleCode || '其他';
}

function getPermissionTypeName(type: string) {
  const map: Record<string, string> = {
    action: '功能操作',
    button: '按钮操作',
    data: '数据范围',
    module: '业务模块',
    page: '页面访问',
  };
  return map[type] || type;
}

function getPermissionOwnerPageName(permission: SystemPermission) {
  if (permission.type === 'page') {
    return permission.name;
  }
  if (permission.parent_code) {
    const parent = permissionMap.value.get(permission.parent_code);
    if (parent) {
      return parent.type === 'page'
        ? parent.name
        : parent.resource_label || parent.name;
    }
  }
  return (
    permission.resource_label ||
    getPermissionModuleName(permission.module || permission.code)
  );
}

function formatGender(gender?: string) {
  const map: Record<string, string> = {
    female: '女',
    male: '男',
    unknown: '未知',
  };
  return gender ? map[gender] || gender : '-';
}

function formatEmploymentStatus(status?: string) {
  const map: Record<string, string> = {
    active: '在职',
    on_leave: '休假中',
    resigned: '已离职',
  };
  return status ? map[status] || status : '-';
}

function getLogDetail(log: SystemOperationLog) {
  return log?.detail && typeof log.detail === 'object' ? log.detail : {};
}

function formatLogOperator(log: SystemOperationLog) {
  const detail = getLogDetail(log);
  const name = log.operator_name || detail.operator_name;
  if (name && log.username && name !== log.username) {
    return `${name}（${log.username}）`;
  }
  return name || log.username || '-';
}

function formatLogAction(log: SystemOperationLog) {
  return log.action_label || log.operation_name || log.action || '-';
}

function formatLogTarget(log: SystemOperationLog) {
  const label = log.target_label;
  const count = Number(log.affected_count) || 0;
  let text = label || '';
  if (count > 1) {
    text = text ? `${text} 等 ${count} 条` : `共 ${count} 条`;
  }
  const id = log.target_id != null && String(log.target_id).trim() ? String(log.target_id).trim() : '';
  if (text && /^\d+$/.test(id) && id !== text) {
    return `${text} / ID ${id}`;
  }
  if (text) return text;
  if (id) return id;
  return '-';
}

function formatLogChange(log: SystemOperationLog) {
  const summary = typeof getLogDetail(log).change_summary === 'string'
    ? getLogDetail(log).change_summary.trim()
    : '';
  return summary || '-';
}

function formatAuditTruncation(log: SystemOperationLog) {
  const detail = getLogDetail(log);
  const entities = Number(detail.omitted_entity_count) || 0;
  const changes = Number(detail.omitted_change_count) || 0;
  return `明细已截断，省略 ${entities} 个对象、${changes} 处变化`;
}

function formatLogSource(source?: string) {
  const map: Record<string, string> = {
    device: '设备',
    job: '定时任务',
    system: '系统',
    user: '用户',
  };
  return source ? map[source] || source : '-';
}

function formatLogChangeType(type?: string) {
  const map: Record<string, string> = {
    create: '新增',
    delete: '删除',
    update: '修改',
  };
  return type ? map[type] || type : '-';
}

function formatAuditValue(
  value: any,
  changeKind?: 'add' | 'remove' | 'update',
  side?: 'after' | 'before',
) {
  if (
    (changeKind === 'add' && side === 'before') ||
    (changeKind === 'remove' && side === 'after')
  ) {
    return '不存在';
  }
  if (value === null || value === undefined || value === '') return '空';
  if (typeof value === 'string') return value;
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

// 目标类型的中文名和下拉选项均由后端提供，筛选时直接传中文名。
const logTargetTypeOptions = ref<string[]>([]);

function formatLogTargetType(log: SystemOperationLog) {
  return log.target_type_label || log.target_type || '-';
}

function applyLogPage(result?: { items?: SystemOperationLog[]; target_type_options?: string[]; total?: number }) {
  logs.value = result?.items || [];
  logTotal.value = result?.total || logs.value.length;
  if (result?.target_type_options) {
    logTargetTypeOptions.value = [...result.target_type_options].sort((a, b) => a.localeCompare(b, 'zh-CN'));
  }
}

function operationLogParams(): SystemOperationLogQuery {
  const selected = (Array.isArray(logTargetType.value) ? logTargetType.value : [logTargetType.value])
    .map((item) => String(item || '').trim())
    .filter(Boolean);
  return {
    ...logQuery,
    target_type: selected.length ? selected : undefined,
  };
}

function formatLogResult(result?: string) {
  const map: Record<string, string> = {
    failed: '失败',
    success: '成功',
  };
  return result ? map[result] || result : '-';
}

function resetRolePermissions() {
  roleForm.bundle_codes = [];
}

function resetBundleForm(bundle?: SystemPermissionBundle) {
  Object.assign(bundleForm, {
    id: bundle?.id,
    code: bundle?.code || '',
    name: bundle?.name || '',
    module: bundle?.module || 'serum',
    description: bundle?.description || '',
    status: bundle?.status || 'active',
    sort_order: bundle?.sort_order || 0,
    permission_codes: bundle?.permission_codes || [],
  });
}

function resetUserForm(user?: SystemUser) {
  Object.assign(userForm, {
    id: user?.id,
    username: user?.username || '',
    display_name: user?.display_name || '',
    openid: user?.openid || '',
    job_no: user?.job_no || '',
    department: user?.department || '',
    group_name: user?.group_name || '',
    position_title: user?.position_title || '',
    gender: user?.gender || '',
    profile_signature: user?.profile_signature || '',
    employment_status: user?.employment_status || 'active',
    email: user?.email || '',
    mobile: user?.mobile || '',
    status: user?.status || 'active',
    is_superuser: Boolean(user?.is_superuser),
    role_ids: user?.role_ids || [],
    password: '',
  });
  userPasswordForm.new_password = '';
}

function resetRoleForm(role?: SystemRole) {
  Object.assign(roleForm, {
    id: role?.id,
    code: role?.code || '',
    name: role?.name || '',
    description: role?.description || '',
    status: role?.status || 'active',
    sort_order: role?.sort_order || 0,
    bundle_codes: role?.bundle_codes || [],
  });
}

function openBundleDialog(bundle?: SystemPermissionBundle) {
  resetBundleForm(bundle);
  bundlePermissionKeyword.value = '';
  bundleViewFilter.value = 'all';
  const selected = new Set(bundleForm.permission_codes);
  const opened = groupPermissionsByModule(permissionsForTable.value)
    .filter(
      (group) =>
        group.code === bundleForm.module ||
        group.pages.some((page) => page.items.some((item) => selected.has(item.code))),
    )
    .map((group) => group.code);
  bundlePermissionOpen.value = opened.length ? opened : [bundleForm.module];
  bundleDialogVisible.value = true;
}

watch(bundlePermissionKeyword, (value) => {
  if (!value.trim()) return;
  bundlePermissionOpen.value = bundlePermissionGroups.value.map((group) => group.code);
});

watch(bundleViewFilter, (mode) => {
  if (mode === 'selected') {
    bundlePermissionOpen.value = bundlePermissionGroups.value.map((group) => group.code);
  }
});

watch(permissionCatalogKeyword, (value) => {
  if (!value.trim()) return;
  permissionCatalogOpen.value = permissionModuleGroups.value.map((group) => group.code);
});

watch(overridePermissionKeyword, (value) => {
  if (!value.trim()) return;
  overridePermissionOpen.value = overridePermissionGroups.value.map((group) => group.code);
});

watch(overrideViewFilter, (mode) => {
  if (mode === 'overridden') {
    overridePermissionOpen.value = overridePermissionGroups.value.map((group) => group.code);
  }
});

function nextCollapseKeys(
  current: string[],
  groups: Array<{ code: string }>,
) {
  const allCodes = groups.map((group) => group.code);
  return current.length >= allCodes.length ? [] : allCodes;
}

function selectPagePermissionsInBundle(
  items: Array<{ bundle_forbidden?: boolean; code: string }>,
  selectAll: boolean,
) {
  const allowedPageCodes = items
    .filter((item) => !item.bundle_forbidden)
    .map((item) => item.code);
  const next = new Set(bundleForm.permission_codes);
  for (const code of allowedPageCodes) {
    if (selectAll) next.add(code);
    else next.delete(code);
  }
  bundleForm.permission_codes = [...next];
}

function clearAllOverrides() {
  const keepSensitiveAllow = canManageSuperuser.value
    ? []
    : overrideForm.allow_codes.filter((code) => permissionMap.value.get(code)?.bundle_forbidden);
  const keepSensitiveDeny = canManageSuperuser.value
    ? []
    : overrideForm.deny_codes.filter((code) => permissionMap.value.get(code)?.bundle_forbidden);
  overrideForm.allow_codes = keepSensitiveAllow;
  overrideForm.deny_codes = keepSensitiveDeny;
}

function jumpToUsersByRole(roleId?: number) {
  if (!roleId || !canManageUsers.value) return;
  userKeyword.value = '';
  userFilters.department = '';
  userFilters.employment_status = '';
  userFilters.gender = '';
  userFilters.group_name = '';
  userFilters.status = '';
  systemAdminRoleFilter.value = '';
  permissionOverrideFilter.value = '';
  userRoleFilter.value = roleId;
  activeTab.value = 'users';
  handleUserSearch();
}

async function moveRoleOrder(role: SystemRole, direction: 'down' | 'up') {
  if (reordering.value || isRoleFiltered.value || !role.id) return;
  const list = [...roles.value];
  const index = list.findIndex((item) => item.id === role.id);
  const targetIndex = direction === 'up' ? index - 1 : index + 1;
  if (index < 0 || targetIndex < 0 || targetIndex >= list.length) return;
  const current = list[index];
  const target = list[targetIndex];
  if (!current || !target) return;
  list[index] = target;
  list[targetIndex] = current;
  list.forEach((item, idx) => {
    item.sort_order = (idx + 1) * 10;
  });
  roles.value = list;
  const ids = list.map((item) => item.id).filter((id): id is number => typeof id === 'number');
  reordering.value = true;
  try {
    await reorderSystemRolesApi(ids, skipGlobalErrorHandler);
    ElMessage.success('角色顺序已保存');
  } catch (error: unknown) {
    notifyApiError(error, { messages: { default: '保存角色顺序失败' } });
    await loadData();
  } finally {
    reordering.value = false;
  }
}

async function moveBundleOrder(bundle: SystemPermissionBundle, direction: 'down' | 'up') {
  if (reordering.value || isBundleFiltered.value || !bundle.id) return;
  const list = [...permissionBundles.value];
  const index = list.findIndex((item) => item.id === bundle.id);
  const targetIndex = direction === 'up' ? index - 1 : index + 1;
  if (index < 0 || targetIndex < 0 || targetIndex >= list.length) return;
  const current = list[index];
  const target = list[targetIndex];
  if (!current || !target) return;
  list[index] = target;
  list[targetIndex] = current;
  list.forEach((item, idx) => {
    item.sort_order = (idx + 1) * 10;
  });
  permissionBundles.value = list;
  const ids = list.map((item) => item.id).filter((id): id is number => typeof id === 'number');
  reordering.value = true;
  try {
    await reorderSystemPermissionBundlesApi(ids, skipGlobalErrorHandler);
    ElMessage.success('权限包顺序已保存');
  } catch (error: unknown) {
    notifyApiError(error, { messages: { default: '保存权限包顺序失败' } });
    await loadData();
  } finally {
    reordering.value = false;
  }
}

const dataRequest = createLatestRequest();
const logRequest = createLatestRequest();

async function loadData() {
  const isLatest = dataRequest.begin();
  loading.value = true;
  errorMessage.value = '';
  try {
    ensureActiveTab();
    const isLatestLogs = canViewLogs.value ? logRequest.begin() : null;
    if (canViewLogs.value) {
      logLoading.value = false;
    }
    const [
      usersBundle,
      roleResult,
      permBundle,
      logResult,
    ] = await Promise.all([
      canManageUsers.value
        ? Promise.all([
            getSystemUsersApi({
              ...userFilters,
              has_admin_role: systemAdminRoleFilter.value,
              has_permission_override: permissionOverrideFilter.value,
              keyword: userKeyword.value.trim(),
              page: userQuery.page,
              page_size: userQuery.page_size,
              role_id: userRoleFilter.value || undefined,
            }, skipGlobalErrorHandler),
            getSystemUserSuggestionsApi({ field: 'department', limit: 200 }),
            getSystemUserSuggestionsApi({ field: 'group_name', limit: 200 }),
          ])
        : Promise.resolve(null),
      canManageRoles.value
        ? getSystemRolesApi(skipGlobalErrorHandler)
        : Promise.resolve(null),
      canManagePermissions.value
        ? Promise.all([
            getSystemPermissionsApi(skipGlobalErrorHandler),
            getSystemPermissionBundlesApi(skipGlobalErrorHandler),
          ])
        : Promise.resolve(null),
      canViewLogs.value
        ? getSystemOperationLogsByQueryApi(operationLogParams(), skipGlobalErrorHandler)
        : Promise.resolve(null),
    ]);
    if (!isLatest()) return;

    if (usersBundle) {
      const [userResult, departments, groups] = usersBundle;
      users.value = userResult?.items || [];
      userTotal.value = userResult?.total || users.value.length;
      activeUserTotal.value = userResult?.active_total || 0;
      fallbackRoleOptions.value = userResult?.role_options || [];
      departmentOptions.value = departments?.items || [];
      groupOptions.value = groups?.items || [];
    } else {
      users.value = [];
      userTotal.value = 0;
      activeUserTotal.value = 0;
      fallbackRoleOptions.value = [];
      selectedUserRows.value = [];
    }

    roles.value = roleResult?.items || [];

    if (permBundle) {
      const [permissionResult, bundleResult] = permBundle;
      permissions.value = permissionResult?.items || [];
      permissionBundles.value = bundleResult?.items || [];
    } else {
      permissions.value = [];
      permissionBundles.value = [];
    }

    if (canViewLogs.value) {
      if (isLatestLogs && isLatestLogs()) applyLogPage(logResult || undefined);
    } else {
      logs.value = [];
      logTotal.value = 0;
    }

    if (!visibleTabs.value.length) {
      errorMessage.value = '当前账号没有用户权限管理明细权限';
    }
  } catch (error: unknown) {
    if (!isLatest()) return;
    errorMessage.value = resolveUserMessage(error, {
      messages: SYSTEM_ERRORS.loadData,
    }).message;
  } finally {
    if (isLatest()) {
      loading.value = false;
      markTabDataFetched();
    }
  }
}

const { markTabDataFetched } = useStaleTabRefresh(loadData);

async function loadLogs() {
  if (!canViewLogs.value) return;
  logQuery.date_start = logDateRange.value?.[0] || '';
  logQuery.date_end = logDateRange.value?.[1] || '';
  const isLatest = logRequest.begin();
  logLoading.value = true;
  try {
    const result = await getSystemOperationLogsByQueryApi(operationLogParams());
    if (!isLatest()) return;
    applyLogPage(result);
  } finally {
    if (isLatest()) logLoading.value = false;
  }
}

async function openLogDetail(log: SystemOperationLog) {
  logDetailVisible.value = true;
  logDetailLoading.value = true;
  selectedLog.value = log;
  expandedAuditEntities.value = new Set();
  try {
    selectedLog.value = await getSystemOperationLogDetailApi(log.id, skipGlobalErrorHandler);
  } catch (error: unknown) {
    notifyApiError(error, { messages: { default: '加载操作日志详情失败' } });
  } finally {
    logDetailLoading.value = false;
  }
}

function visibleAuditChanges(item: NonNullable<SystemOperationLog['items']>[number]) {
  const changes = item.changes || [];
  if (
    changes.length <= AUDIT_CHANGE_PREVIEW ||
    expandedAuditEntities.value.has(item.id)
  ) {
    return changes;
  }
  return changes.slice(0, AUDIT_CHANGE_PREVIEW);
}

function toggleAuditChanges(itemId: number) {
  const next = new Set(expandedAuditEntities.value);
  if (next.has(itemId)) next.delete(itemId);
  else next.add(itemId);
  expandedAuditEntities.value = next;
}

function resetUserFilters() {
  userKeyword.value = '';
  userFilters.department = '';
  userFilters.employment_status = '';
  userFilters.gender = '';
  userFilters.group_name = '';
  userFilters.status = '';
  systemAdminRoleFilter.value = '';
  permissionOverrideFilter.value = '';
  userRoleFilter.value = '';
  handleUserSearch();
}

function resetLogFilters() {
  logQuery.action = '';
  logQuery.change = '';
  logQuery.error_message = '';
  logQuery.operator = '';
  logQuery.result = '';
  logQuery.source = '';
  logQuery.target = '';
  logQuery.date_start = '';
  logQuery.date_end = '';
  logQuery.page = 1;
  logTargetType.value = '';
  logDateRange.value = [];
  void loadLogs();
}

function handleUserSearch() {
  userQuery.page = 1;
  selectedUserRows.value = [];
  loadData();
}

function handleUserPageChange(page: number) {
  userQuery.page = page;
  selectedUserRows.value = [];
  loadData();
}

async function fetchUserSuggestions(
  field: 'department' | 'group_name' | 'keyword',
  query: string,
  callback: (items: Array<{ value: string }>) => void,
) {
  try {
    const result = await getSystemUserSuggestionsApi({
      field,
      keyword: query,
      limit: 20,
    });
    callback((result?.items || []).map((value) => ({ value })));
  } catch {
    callback([]);
  }
}

function fetchKeywordSuggestions(query: string, callback: (items: Array<{ value: string }>) => void) {
  fetchUserSuggestions('keyword', query, callback);
}

function handleUserSuggestionSelect() {
  handleUserSearch();
}

function openUserDialog(user?: SystemUser) {
  resetUserForm(user);
  userDialogVisible.value = true;
}

function openPasswordDialog(user: SystemUser) {
  if (!user.id) return;
  selectedPasswordUser.value = user;
  userPasswordForm.new_password = '';
  passwordDialogVisible.value = true;
}

function handleUserSelectionChange(rows: SystemUser[]) {
  selectedUserRows.value = rows;
}

function openBatchRoleDialog() {
  if (!selectedUserRows.value.length) {
    ElMessage.warning('请先勾选用户');
    return;
  }
  batchRoleForm.mode = 'replace';
  batchRoleForm.role_ids = [];
  batchRoleDialogVisible.value = true;
}

async function saveBatchRoles() {
  const userIds = selectedUserRows.value
    .map((user) => user.id)
    .filter((id): id is number => typeof id === 'number');
  if (!userIds.length) {
    ElMessage.warning('请先勾选用户');
    return;
  }
  if (!batchRoleForm.role_ids.length) {
    ElMessage.warning('请选择角色');
    return;
  }

  saving.value = true;
  try {
    await batchUpdateSystemUserRolesApi({
      mode: batchRoleForm.mode,
      role_ids: batchRoleForm.role_ids,
      target_id: userIds.join(','),
      target_label: `共 ${userIds.length} 个用户`,
      user_ids: userIds,
    });
    ElMessage.success('角色已批量更新');
    batchRoleDialogVisible.value = false;
    await loadData();
  } finally {
    saving.value = false;
  }
}

async function saveUser() {
  if (!userForm.username.trim()) {
    ElMessage.warning('请输入用户名');
    return;
  }
  if (!userForm.id && (!userForm.password || userForm.password.length < 6)) {
    ElMessage.warning('新增用户需要设置至少 6 位登录密码');
    return;
  }

  saving.value = true;
  try {
    await saveSystemUserApi(userForm);
    ElMessage.success('用户已保存');
    userDialogVisible.value = false;
    await loadData();
  } finally {
    saving.value = false;
  }
}

async function deleteUser() {
  if (!userForm.id) return;
  const confirmed = await ElMessageBox.confirm(
    `确认删除账号 ${userForm.username} 吗？相关角色关系和个人权限覆盖会一并清理。`,
    '删除账号',
    {
      cancelButtonText: '取消',
      confirmButtonText: '删除',
      type: 'warning',
    },
  ).catch(() => false);
  if (!confirmed) return;

  saving.value = true;
  try {
    await deleteSystemUserApi(userForm.id, {
      display_name: userForm.display_name,
      target_label: userForm.display_name || userForm.username,
      username: userForm.username,
    });
    ElMessage.success('账号已删除');
    userDialogVisible.value = false;
    await loadData();
  } finally {
    saving.value = false;
  }
}

function generateTemporaryPassword() {
  const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789@#$%';
  const values = new Uint32Array(12);
  crypto.getRandomValues(values);
  return [...values].map((value) => chars[value % chars.length]).join('');
}

function fillInitialPassword() {
  userForm.password = generateTemporaryPassword();
}

function fillResetPassword() {
  userPasswordForm.new_password = generateTemporaryPassword();
}

async function resetCurrentUserPassword() {
  if (!selectedPasswordUser.value?.id) return;
  if (userPasswordForm.new_password.length < 6) {
    ElMessage.warning('请输入至少 6 位新密码');
    return;
  }
  saving.value = true;
  try {
    await resetSystemUserPasswordApi(
      selectedPasswordUser.value.id,
      userPasswordForm.new_password,
      {
        target_label:
          selectedPasswordUser.value.display_name || selectedPasswordUser.value.username,
        username: selectedPasswordUser.value.username,
      },
    );
    userPasswordForm.new_password = '';
    passwordDialogVisible.value = false;
    ElMessage.success('密码已重置');
  } finally {
    saving.value = false;
  }
}

async function openOverrideDialog(user: SystemUser) {
  if (!user.id) return;
  selectedOverrideUser.value = user;
  userOverrideData.value = null;
  overrideForm.allow_codes = [];
  overrideForm.deny_codes = [];
  overrideForm.reason = '';
  overridePermissionKeyword.value = '';
  overrideViewFilter.value = 'all';
  overridePermissionOpen.value = [];
  overrideDialogVisible.value = true;
  overrideLoading.value = true;
  try {
    const result = await getSystemUserPermissionOverridesApi(user.id, skipGlobalErrorHandler);
    userOverrideData.value = result;
    overrideForm.allow_codes = result.overrides
      .filter((item) => item.effect === 'allow')
      .map((item) => item.permission_code);
    overrideForm.deny_codes = result.overrides
      .filter((item) => item.effect === 'deny')
      .map((item) => item.permission_code);
    const distinctReasons = [
      ...new Set(result.overrides.map((item) => (item.reason || '').trim()).filter(Boolean)),
    ];
    overrideForm.reason = distinctReasons.length === 1 ? distinctReasons[0] || '' : '';
    const marked = new Set([...overrideForm.allow_codes, ...overrideForm.deny_codes]);
    overridePermissionOpen.value = groupPermissionsByModule(overridePermissionRows.value)
      .filter((group) =>
        group.pages.some((page) => page.items.some((item) => marked.has(item.code))),
      )
      .map((group) => group.code);
  } catch (error: unknown) {
    userOverrideData.value = null;
    overrideForm.allow_codes = [];
    overrideForm.deny_codes = [];
    overrideForm.reason = '';
    notifyApiError(error, { messages: SYSTEM_ERRORS.loadOverride });
  } finally {
    overrideLoading.value = false;
  }
}

function toggleOverridePermission(code: string, effect: 'allow' | 'deny', checked: boolean) {
  const target = effect === 'allow' ? overrideForm.allow_codes : overrideForm.deny_codes;
  const other = effect === 'allow' ? overrideForm.deny_codes : overrideForm.allow_codes;
  if (checked && !target.includes(code)) {
    target.push(code);
  }
  if (!checked) {
    const index = target.indexOf(code);
    if (index >= 0) target.splice(index, 1);
  }
  if (checked) {
    const otherIndex = other.indexOf(code);
    if (otherIndex >= 0) other.splice(otherIndex, 1);
  }
}

async function saveUserOverrides() {
  if (!selectedOverrideUser.value?.id) return;
  saving.value = true;
  try {
    await saveSystemUserPermissionOverridesApi(selectedOverrideUser.value.id, {
      allow_codes: overrideForm.allow_codes,
      deny_codes: overrideForm.deny_codes,
      reason: overrideForm.reason,
      target_label:
        selectedOverrideUser.value.display_name || selectedOverrideUser.value.username,
    });
    ElMessage.success('个人权限已保存');
    overrideDialogVisible.value = false;
    await loadData();
  } finally {
    saving.value = false;
  }
}

function openRoleDialog(role?: SystemRole) {
  resetRoleForm(role);
  roleBundleKeyword.value = '';
  roleBundleViewFilter.value = 'all';
  roleDialogVisible.value = true;
}

async function saveRole() {
  if (!roleForm.code.trim() || !roleForm.name.trim()) {
    ElMessage.warning('请输入角色编码和角色名称');
    return;
  }

  saving.value = true;
  try {
    await saveSystemRoleApi(roleForm);
    ElMessage.success('角色已保存');
    roleDialogVisible.value = false;
    await loadData();
  } finally {
    saving.value = false;
  }
}

async function deleteRole() {
  if (!roleForm.id) return;
  const confirmed = await ElMessageBox.confirm(
    `确认删除角色 ${roleForm.name || roleForm.code} 吗？用户角色关系会一并清理。`,
    '删除角色',
    {
      cancelButtonText: '取消',
      confirmButtonText: '删除',
      type: 'warning',
    },
  ).catch(() => false);
  if (!confirmed) return;

  saving.value = true;
  try {
    await deleteSystemRoleApi(roleForm.id, {
      code: roleForm.code,
      name: roleForm.name,
      target_label: roleForm.name || roleForm.code,
    });
    ElMessage.success('角色已删除');
    roleDialogVisible.value = false;
    await loadData();
  } finally {
    saving.value = false;
  }
}

async function saveBundle() {
  if (!bundleForm.code.trim() || !bundleForm.name.trim()) {
    ElMessage.warning('请输入权限包编码和名称');
    return;
  }

  saving.value = true;
  try {
    await saveSystemPermissionBundleApi(bundleForm);
    ElMessage.success('权限包已保存');
    bundleDialogVisible.value = false;
    await loadData();
  } finally {
    saving.value = false;
  }
}

async function deleteBundle() {
  if (!bundleForm.id) return;
  const confirmed = await ElMessageBox.confirm(
    `确认删除权限包 ${bundleForm.name || bundleForm.code} 吗？角色引用和包内权限点关系会一并清理。`,
    '删除权限包',
    {
      cancelButtonText: '取消',
      confirmButtonText: '删除',
      type: 'warning',
    },
  ).catch(() => false);
  if (!confirmed) return;

  saving.value = true;
  try {
    await deleteSystemPermissionBundleApi(bundleForm.id, {
      code: bundleForm.code,
      name: bundleForm.name,
      target_label: bundleForm.name || bundleForm.code,
    });
    ElMessage.success('权限包已删除');
    bundleDialogVisible.value = false;
    await loadData();
  } finally {
    saving.value = false;
  }
}

function statusTagType(status?: string) {
  return status === 'active' ? 'success' : 'info';
}

function handleLogSearch() {
  logQuery.page = 1;
  void loadLogs();
}

function handleLogPageChange(page: number) {
  logQuery.page = page;
  void loadLogs();
}

onMounted(loadData);
</script>

<template>
  <div class="system-page">
    <div class="system-header">
      <div>
        <h2>用户权限</h2>
        <p>账号、角色权限、个人权限覆盖与操作审计</p>
      </div>
      <el-button :loading="loading" type="primary" @click="loadData">
        刷新数据
      </el-button>
    </div>

    <el-alert
      v-if="errorMessage"
      class="section-gap"
      :title="errorMessage"
      show-icon
      type="error"
    />

    <el-row :gutter="12" class="summary-row">
      <el-col :lg="6" :sm="12" :xs="24">
        <el-card shadow="never" class="summary-card">
          <span>用户</span>
          <strong>{{ activeUsersCount }} / {{ userTotal }}</strong>
        </el-card>
      </el-col>
      <el-col :lg="6" :sm="12" :xs="24">
        <el-card shadow="never" class="summary-card">
          <span>角色</span>
          <strong>{{ activeRolesCount }} / {{ roles.length }}</strong>
        </el-card>
      </el-col>
      <el-col :lg="6" :sm="12" :xs="24">
        <el-card shadow="never" class="summary-card">
          <span>权限包</span>
          <strong>{{ activePermissionBundlesCount }} / {{ permissionBundles.length }}</strong>
        </el-card>
      </el-col>
      <el-col :lg="6" :sm="12" :xs="24">
        <el-card shadow="never" class="summary-card">
          <span>权限点</span>
          <strong>{{ permissions.length }}</strong>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="main-card">
      <el-tabs v-model="activeTab">
        <el-tab-pane v-if="canManageUsers" label="用户管理" name="users">
          <div class="table-toolbar">
            <div class="filter-line">
              <el-autocomplete
                v-model="userKeyword"
                clearable
                :debounce="250"
                :fetch-suggestions="fetchKeywordSuggestions"
                placeholder="搜索账号、姓名、工号"
                style="--filter-size: 220px"
                value-key="value"
                @clear="handleUserSearch"
                @keyup.enter="handleUserSearch"
                @select="handleUserSuggestionSelect"
              />
              <ListFilterSelect
                v-model="userFilters.department"
                clearable
                filterable
                placeholder="部门"
                style="--filter-size: 140px"
                @change="handleUserSearch"
                @clear="handleUserSearch"
              >
                <el-option v-for="item in departmentOptions" :key="item" :label="item" :value="item" />
              </ListFilterSelect>
              <ListFilterSelect
                v-model="userFilters.group_name"
                clearable
                filterable
                placeholder="组别"
                style="--filter-size: 140px"
                @change="handleUserSearch"
                @clear="handleUserSearch"
              >
                <el-option v-for="item in groupOptions" :key="item" :label="item" :value="item" />
              </ListFilterSelect>
              <ListFilterSelect
                v-model="userFilters.gender"
                clearable
                placeholder="性别"
                style="--filter-size: 120px"
                @change="handleUserSearch"
                @clear="handleUserSearch"
              >
                <el-option label="男" value="male" />
                <el-option label="女" value="female" />
                <el-option label="未知" value="unknown" />
              </ListFilterSelect>
              <ListFilterSelect
                v-model="userFilters.status"
                clearable
                placeholder="账号状态"
                style="--filter-size: 120px"
                @change="handleUserSearch"
                @clear="handleUserSearch"
              >
                <el-option label="启用" value="active" />
                <el-option label="禁用" value="disabled" />
              </ListFilterSelect>
              <ListFilterSelect
                v-model="userFilters.employment_status"
                clearable
                placeholder="在职状态"
                style="--filter-size: 120px"
                @change="handleUserSearch"
                @clear="handleUserSearch"
              >
                <el-option label="在职" value="active" />
                <el-option label="休假中" value="on_leave" />
                <el-option label="已离职" value="resigned" />
              </ListFilterSelect>
              <ListFilterSelect
                v-model="userRoleFilter"
                clearable
                filterable
                placeholder="角色"
                style="--filter-size: 150px"
                @change="handleUserSearch"
                @clear="handleUserSearch"
              >
                <el-option label="全部角色" value="all" />
                <el-option
                  v-for="role in rolesWithId"
                  :key="role.id"
                  :label="role.name"
                  :value="role.id"
                />
              </ListFilterSelect>
              <ListFilterSelect
                v-model="systemAdminRoleFilter"
                clearable
                placeholder="管理身份"
                style="--filter-size: 120px"
                @change="handleUserSearch"
                @clear="handleUserSearch"
              >
                <el-option label="是" value="yes" />
                <el-option label="否" value="no" />
              </ListFilterSelect>
              <ListFilterSelect
                v-model="permissionOverrideFilter"
                clearable
                placeholder="个人特批"
                style="--filter-size: 120px"
                @change="handleUserSearch"
                @clear="handleUserSearch"
              >
                <el-option label="有" value="yes" />
                <el-option label="无" value="no" />
              </ListFilterSelect>
              <el-button class="filter-line-keep" :loading="loading" title="右键清空筛选" @click="handleUserSearch" @contextmenu.prevent="resetUserFilters">查询</el-button>
            </div>
            <el-space class="filter-actions">
              <el-button @click="openBatchRoleDialog">
                批量设置角色
              </el-button>
              <el-button type="primary" @click="openUserDialog()">
                新增用户
              </el-button>
            </el-space>
          </div>

          <el-table
            v-loading="loading"
            :data="usersForTable"
            border
            stripe
            @selection-change="handleUserSelectionChange"
          >
            <el-table-column type="selection" width="44" :selectable="canManageAccount" />
            <el-table-column prop="username" label="账号" width="126" show-overflow-tooltip />
            <el-table-column prop="display_name" label="姓名" width="92" show-overflow-tooltip />
            <el-table-column prop="job_no_text" label="工号" width="90" show-overflow-tooltip />
            <el-table-column prop="org_summary" label="部门/组别" min-width="210" show-overflow-tooltip />
            <el-table-column prop="role_names" label="角色" min-width="190" show-overflow-tooltip />
            <el-table-column align="center" label="个人特批" width="88">
              <template #default="{ row }">
                <el-button
                  v-if="row.override_count && canManagePermissions"
                  link
                  type="warning"
                  @click="openOverrideDialog(row)"
                >
                  {{ row.override_count }} 项
                </el-button>
                <el-tag v-else-if="row.override_count" size="small" type="warning">
                  {{ row.override_count }} 项
                </el-tag>
                <span v-else class="muted-cell">-</span>
              </template>
            </el-table-column>
            <el-table-column align="center" prop="employment_status_text" label="在职状态" width="84" />
            <el-table-column align="center" label="状态" width="78">
              <template #default="{ row }">
                <el-tag size="small" :type="statusTagType(row.status)">
                  {{ row.status === 'active' ? '启用' : '禁用' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column align="center" label="管理身份" width="88">
              <template #default="{ row }">
                <el-tag v-if="row.admin_identity === 'superuser'" size="small" type="danger">
                  超管
                </el-tag>
                <el-tag v-else-if="row.admin_identity === 'admin_role'" size="small" type="warning">
                  管理员
                </el-tag>
                <span v-else class="muted-cell">-</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="248" fixed="right">
              <template #default="{ row }">
                <div class="row-actions">
                  <el-button
                    v-if="canManageAccount(row)"
                    link
                    type="primary"
                    @click="openUserDialog(row)"
                  >
                    编辑资料
                  </el-button>
                  <el-button
                    v-if="canManagePermissions"
                    link
                    type="success"
                    @click="openOverrideDialog(row)"
                  >
                    个人权限
                  </el-button>
                  <el-button
                    v-if="canManageAccount(row)"
                    link
                    type="warning"
                    @click="openPasswordDialog(row)"
                  >
                    账号密码
                  </el-button>
                </div>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-line">
            <el-pagination
              background
              layout="prev, pager, next, total"
              :current-page="userQuery.page"
              :page-size="userQuery.page_size"
              :total="userTotal"
              @current-change="handleUserPageChange"
            />
          </div>
        </el-tab-pane>

        <el-tab-pane v-if="canManageRoles" label="角色管理" name="roles">
          <div class="table-toolbar">
            <div class="filter-line">
              <el-input
                v-model="roleKeyword"
                clearable
                placeholder="搜索角色名称、编码、描述或权限包"
                style="--filter-size: 280px"
              />
              <span class="hint-text filter-line-keep">角色按业务岗位组织权限包；个人例外在用户管理中单独授权</span>
            </div>
            <el-button type="primary" @click="openRoleDialog()">
              新增角色
            </el-button>
          </div>

          <el-table v-loading="loading" :data="rolesForTable" border row-key="code" stripe>
            <el-table-column align="center" label="序号" type="index" width="60" />
            <el-table-column label="角色名称" width="156" show-overflow-tooltip>
              <template #default="{ row }">
                <span class="primary-name">{{ row.name }}</span>
              </template>
            </el-table-column>
            <el-table-column label="关联权限包" min-width="220">
              <template #default="{ row }">
                <div v-if="row.bundle_list.length" class="inline-tag-list">
                  <el-tag
                    v-for="bundleName in row.bundle_list"
                    :key="bundleName"
                    effect="plain"
                    size="small"
                    type="info"
                  >
                    {{ bundleName }}
                  </el-tag>
                </div>
                <span v-else class="muted-cell">-</span>
              </template>
            </el-table-column>
            <el-table-column prop="description" label="职责说明" min-width="230" show-overflow-tooltip />
            <el-table-column label="角色编码" width="205" show-overflow-tooltip>
              <template #default="{ row }">
                <span class="code-cell">{{ row.code }}</span>
              </template>
            </el-table-column>
            <el-table-column align="center" prop="permission_count" label="权限数" width="78" />
            <el-table-column align="center" label="用户数" width="78">
              <template #default="{ row }">
                <el-button
                  v-if="canManageUsers && row.user_count"
                  link
                  type="primary"
                  @click="jumpToUsersByRole(row.id)"
                >
                  {{ row.user_count }}
                </el-button>
                <span v-else class="muted-cell">{{ row.user_count }}</span>
              </template>
            </el-table-column>
            <el-table-column align="center" label="状态" width="78">
              <template #default="{ row }">
                <el-tag size="small" :type="statusTagType(row.status)">
                  {{ row.status === 'active' ? '启用' : '禁用' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column align="center" label="顺序" width="96">
              <template #default="{ row, $index }">
                <el-space :size="6" class="sort-actions">
                  <el-button
                    class="sort-btn-square"
                    :disabled="reordering || isRoleFiltered || $index === 0"
                    plain
                    size="small"
                    :icon="ArrowUp"
                    :title="isRoleFiltered ? '清空搜索后可调整顺序' : '上移'"
                    @click="moveRoleOrder(row, 'up')"
                  />
                  <el-button
                    class="sort-btn-square"
                    :disabled="reordering || isRoleFiltered || $index >= rolesForTable.length - 1"
                    plain
                    size="small"
                    :icon="ArrowDown"
                    :title="isRoleFiltered ? '清空搜索后可调整顺序' : '下移'"
                    @click="moveRoleOrder(row, 'down')"
                  />
                </el-space>
              </template>
            </el-table-column>
            <el-table-column align="center" label="操作" width="76" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" @click="openRoleDialog(row)">
                  编辑
                </el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane v-if="canManagePermissions" label="权限包" name="bundles">
          <div class="table-toolbar">
            <div class="filter-line">
              <el-input
                v-model="bundleKeyword"
                clearable
                placeholder="搜索权限包名称、编码、描述或角色"
                style="--filter-size: 280px"
              />
              <ListFilterSelect
                v-model="bundleModuleFilter"
                clearable
                placeholder="业务模块"
                style="--filter-size: 140px"
              >
                <el-option
                  v-for="item in BUNDLE_MODULE_OPTIONS"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </ListFilterSelect>
              <span class="hint-text filter-line-keep">权限包按职责粒度封装底层权限点，供角色组合引用</span>
            </div>
            <el-button type="primary" @click="openBundleDialog()">
              新增权限包
            </el-button>
          </div>

          <el-table v-loading="loading" :data="bundlesForTable" border row-key="code" stripe>
            <el-table-column align="center" label="序号" type="index" width="60" />
            <el-table-column align="center" label="业务模块" width="104">
              <template #default="{ row }">
                <el-tag effect="plain" size="small">{{ row.module_name }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="权限包名称" width="160" show-overflow-tooltip>
              <template #default="{ row }">
                <span class="primary-name">{{ row.name }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="description" label="功能说明" min-width="230" show-overflow-tooltip />
            <el-table-column prop="role_names" label="关联角色" min-width="190" show-overflow-tooltip />
            <el-table-column label="权限包编码" width="195" show-overflow-tooltip>
              <template #default="{ row }">
                <span class="code-cell">{{ row.code }}</span>
              </template>
            </el-table-column>
            <el-table-column align="center" prop="permission_count" label="权限数" width="78" />
            <el-table-column align="center" label="状态" width="78">
              <template #default="{ row }">
                <el-tag size="small" :type="statusTagType(row.status)">
                  {{ row.status_text }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column align="center" label="顺序" width="96">
              <template #default="{ row, $index }">
                <el-space :size="6" class="sort-actions">
                  <el-button
                    class="sort-btn-square"
                    :disabled="reordering || isBundleFiltered || $index === 0"
                    plain
                    size="small"
                    :icon="ArrowUp"
                    :title="isBundleFiltered ? '清空筛选后可调整顺序' : '上移'"
                    @click="moveBundleOrder(row, 'up')"
                  />
                  <el-button
                    class="sort-btn-square"
                    :disabled="reordering || isBundleFiltered || $index >= bundlesForTable.length - 1"
                    plain
                    size="small"
                    :icon="ArrowDown"
                    :title="isBundleFiltered ? '清空筛选后可调整顺序' : '下移'"
                    @click="moveBundleOrder(row, 'down')"
                  />
                </el-space>
              </template>
            </el-table-column>
            <el-table-column align="center" label="操作" width="76" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" @click="openBundleDialog(row)">
                  编辑
                </el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane v-if="canManagePermissions" label="权限点" name="permissions">
          <div class="table-toolbar">
            <div class="filter-line">
              <el-input
                v-model="permissionCatalogKeyword"
                clearable
                placeholder="搜索权限名称、页面或权限码"
                style="--filter-size: 280px"
              />
              <ListFilterSelect
                v-model="permissionCatalogModuleFilter"
                clearable
                placeholder="业务模块"
                style="--filter-size: 140px"
              >
                <el-option
                  v-for="item in BUNDLE_MODULE_OPTIONS.filter((opt) => opt.value !== 'common')"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </ListFilterSelect>
              <span class="hint-text filter-line-keep">权限点由各业务模块代码注册，只读展示</span>
            </div>
            <el-button
              v-if="permissionModuleGroups.length"
              link
              type="primary"
              @click="permissionCatalogOpen = nextCollapseKeys(permissionCatalogOpen, permissionModuleGroups)"
            >
              {{ permissionCatalogOpen.length >= permissionModuleGroups.length ? '全部收起' : '全部展开' }}
            </el-button>
          </div>
          <el-empty v-if="!permissionModuleGroups.length" description="没有匹配的权限点" />
          <el-collapse v-else v-model="permissionCatalogOpen" class="permission-collapse">
            <el-collapse-item
              v-for="group in permissionModuleGroups"
              :key="group.code"
              :name="group.code"
            >
              <template #title>
                <span class="permission-module-title">{{ group.name }}</span>
                <span class="permission-module-count">{{ group.count }} 项</span>
              </template>
              <div
                v-for="page in group.pages"
                :key="page.name"
                class="permission-table-group"
              >
                <div class="permission-table-title">{{ page.name }}</div>
                <el-table v-loading="loading" :data="page.items" border size="small" stripe>
                  <el-table-column prop="name" label="权限名称" min-width="170" />
                  <el-table-column prop="type_name" label="类型" width="100" />
                  <el-table-column prop="code" label="权限码" min-width="240" show-overflow-tooltip />
                  <el-table-column prop="route_path_text" label="页面路由" min-width="200" show-overflow-tooltip />
                  <el-table-column label="授权说明" width="140">
                    <template #default="{ row }">
                      <el-tag v-if="row.bundle_forbidden" size="small" type="warning">
                        仅个人特批
                      </el-tag>
                      <span v-else-if="row.bundle_count" class="muted-cell">
                        已入 {{ row.bundle_count }} 个包
                      </span>
                      <span v-else class="muted-cell">按需单独授权</span>
                    </template>
                  </el-table-column>
                </el-table>
              </div>
            </el-collapse-item>
          </el-collapse>
        </el-tab-pane>

        <el-tab-pane v-if="canViewLogs" label="操作日志" name="logs">
          <div class="table-toolbar">
            <div class="filter-line">
              <el-input
                v-model="logQuery.operator"
                clearable
                placeholder="搜索账号、用户"
                style="--filter-size: 200px"
                @keyup.enter="handleLogSearch"
              />
              <el-input
                v-model="logQuery.action"
                clearable
                placeholder="操作"
                style="--filter-size: 120px"
                @keyup.enter="handleLogSearch"
              />
              <ListFilterSelect
                v-model="logTargetType"
                clearable
                filterable
                placeholder="目标类型"
                style="--filter-size: 120px"
              >
                <el-option
                  v-for="label in logTargetTypeOptions"
                  :key="label"
                  :label="label"
                  :value="label"
                />
              </ListFilterSelect>
              <el-input
                v-model="logQuery.target"
                clearable
                placeholder="目标"
                style="--filter-size: 120px"
                @keyup.enter="handleLogSearch"
              />
              <ListFilterSelect v-model="logQuery.source" clearable placeholder="来源" style="--filter-size: 120px">
                <el-option label="用户" value="user" />
                <el-option label="设备" value="device" />
                <el-option label="定时任务" value="job" />
                <el-option label="系统" value="system" />
              </ListFilterSelect>
              <el-input
                v-model="logQuery.change"
                clearable
                placeholder="变更"
                style="--filter-size: 120px"
                @keyup.enter="handleLogSearch"
              />
              <ListFilterSelect v-model="logQuery.result" clearable placeholder="结果" style="--filter-size: 120px">
                <el-option label="成功" value="success" />
                <el-option label="失败" value="failed" />
              </ListFilterSelect>
              <el-input
                v-model="logQuery.error_message"
                clearable
                placeholder="失败原因"
                style="--filter-size: 120px"
                @keyup.enter="handleLogSearch"
              />
              <el-date-picker
                v-model="logDateRange"
                end-placeholder="结束日期"
                range-separator="至"
                start-placeholder="开始日期"
                style="--filter-size: 250px"
                type="daterange"
                value-format="YYYY-MM-DD"
              />
              <el-button class="filter-line-keep" :loading="loading || logLoading" title="右键清空筛选" @click="handleLogSearch" @contextmenu.prevent="resetLogFilters">查询</el-button>
            </div>
          </div>

          <el-table v-loading="loading || logLoading" :data="logs" border stripe>
            <el-table-column label="操作人" min-width="190" show-overflow-tooltip>
              <template #default="{ row }">
                {{ formatLogOperator(row) }}
              </template>
            </el-table-column>
            <el-table-column label="操作" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">
                {{ formatLogAction(row) }}
              </template>
            </el-table-column>
            <el-table-column label="目标类型" min-width="100" show-overflow-tooltip>
              <template #default="{ row }">
                {{ formatLogTargetType(row) }}
              </template>
            </el-table-column>
            <el-table-column label="目标" min-width="280" show-overflow-tooltip>
              <template #default="{ row }">
                {{ formatLogTarget(row) }}
              </template>
            </el-table-column>
            <el-table-column label="来源" min-width="60">
              <template #default="{ row }">
                {{ formatLogSource(row.source) }}
              </template>
            </el-table-column>
            <el-table-column label="变更" min-width="400" show-overflow-tooltip>
              <template #default="{ row }">
                {{ formatLogChange(row) }}
              </template>
            </el-table-column>
            <el-table-column label="结果" min-width="60">
              <template #default="{ row }">
                {{ formatLogResult(row.result) }}
              </template>
            </el-table-column>
            <el-table-column
              prop="error_message"
              label="失败原因"
              min-width="120"
              show-overflow-tooltip
            />
            <el-table-column prop="created_at" label="时间" min-width="180" />
            <el-table-column label="详情" fixed="right" min-width="60">
              <template #default="{ row }">
                <el-button link type="primary" @click="openLogDetail(row)">查看</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-line">
            <el-pagination
              background
              layout="prev, pager, next, total"
              :current-page="logQuery.page"
              :page-size="logQuery.page_size"
              :total="logTotal"
              @current-change="handleLogPageChange"
            />
          </div>
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <el-dialog
      v-model="logDetailVisible"
      title="操作日志详情"
      width="980px"
      align-center
    >
      <div v-loading="logDetailLoading" class="audit-detail">
        <div v-if="selectedLog" class="audit-detail__meta">
          <span><strong>操作：</strong>{{ formatLogAction(selectedLog) }}</span>
          <span><strong>操作人：</strong>{{ formatLogOperator(selectedLog) }}</span>
          <span><strong>来源：</strong>{{ formatLogSource(selectedLog.source) }}</span>
          <span><strong>结果：</strong>{{ formatLogResult(selectedLog.result) }}</span>
          <span><strong>Request ID：</strong>{{ selectedLog.request_id || '-' }}</span>
          <span><strong>来源 IP：</strong>{{ selectedLog.ip_address || '-' }}</span>
        </div>
        <el-alert
          v-if="selectedLog?.error_message"
          :closable="false"
          :title="selectedLog.error_message"
          class="section-gap"
          show-icon
          type="error"
        />
        <el-alert
          v-if="selectedLog?.detail?.truncated"
          :closable="false"
          :title="formatAuditTruncation(selectedLog)"
          class="section-gap"
          show-icon
          type="warning"
        />
        <template v-if="selectedLog?.items?.length">
          <section v-for="item in selectedLog.items" :key="item.id" class="audit-entity">
            <header class="audit-entity__header">
              <strong>{{ item.entity_label || item.entity_id || item.entity_type }}</strong>
              <el-tag size="small">{{ formatLogChangeType(item.change_type) }}</el-tag>
              <span>{{ item.entity_type_label || item.table_name }} · {{ item.change_count }} 处变化</span>
            </header>
            <el-table
              v-if="item.changes?.length"
              :data="visibleAuditChanges(item)"
              border
              size="small"
            >
              <el-table-column prop="label" label="字段 / 单元格" min-width="220" show-overflow-tooltip />
              <el-table-column label="变更前" min-width="300" show-overflow-tooltip>
                <template #default="{ row }">
                  {{ formatAuditValue(row.before, row.change_kind, 'before') }}
                </template>
              </el-table-column>
              <el-table-column label="变更后" min-width="300" show-overflow-tooltip>
                <template #default="{ row }">
                  {{ formatAuditValue(row.after, row.change_kind, 'after') }}
                </template>
              </el-table-column>
            </el-table>
            <div
              v-if="(item.changes?.length || 0) > AUDIT_CHANGE_PREVIEW"
              class="audit-entity__more"
            >
              <el-button link type="primary" @click="toggleAuditChanges(item.id)">
                {{
                  expandedAuditEntities.has(item.id)
                    ? '收起'
                    : `展开全部（共 ${item.changes?.length || 0} 处）`
                }}
              </el-button>
            </div>
            <el-empty
              v-if="!item.changes?.length"
              :image-size="48"
              description="该操作没有字段级差异"
            />
          </section>
        </template>
        <el-empty v-else description="本次操作没有实体变更明细" />
      </div>
    </el-dialog>

    <el-dialog v-model="userDialogVisible" title="用户资料" width="820px">
      <el-form :model="userForm" label-width="110px">
        <div class="dialog-section">
          <div class="dialog-section-title">账号信息</div>
          <el-row :gutter="12">
            <el-col :span="12">
              <el-form-item label="账号">
                <el-input
                  v-model="userForm.username"
                  :disabled="Boolean(userForm.id)"
                  placeholder="登录账号"
                />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="姓名">
                <el-input v-model="userForm.display_name" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="工号">
                <el-input v-model="userForm.job_no" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="账号状态">
                <el-select v-model="userForm.status" style="width: 100%">
                  <el-option label="启用" value="active" />
                  <el-option label="禁用" value="disabled" />
                </el-select>
              </el-form-item>
            </el-col>
            <el-col v-if="!userForm.id" :span="24">
              <el-form-item label="初始密码">
                <el-input
                  v-model="userForm.password"
                  placeholder="新增用户必须设置初始密码"
                  show-password
                  type="password"
                >
                  <template #append>
                    <el-button @click="fillInitialPassword">生成临时密码</el-button>
                  </template>
                </el-input>
              </el-form-item>
            </el-col>
          </el-row>
        </div>

        <div class="dialog-section">
          <div class="dialog-section-title">组织资料</div>
          <el-row :gutter="12">
            <el-col :span="12">
              <el-form-item label="部门">
                <el-input v-model="userForm.department" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="组别">
                <el-input v-model="userForm.group_name" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="职位">
                <el-input v-model="userForm.position_title" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="在职状态">
                <el-select v-model="userForm.employment_status" style="width: 100%">
                  <el-option label="在职" value="active" />
                  <el-option label="休假中" value="on_leave" />
                  <el-option label="已离职" value="resigned" />
                </el-select>
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="性别">
                <el-select v-model="userForm.gender" clearable style="width: 100%">
                  <el-option label="男" value="male" />
                  <el-option label="女" value="female" />
                  <el-option label="未知" value="unknown" />
                </el-select>
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="手机号">
                <el-input v-model="userForm.mobile" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="邮箱">
                <el-input v-model="userForm.email" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="云之家 OpenID">
                <el-input v-model="userForm.openid" />
              </el-form-item>
            </el-col>
            <el-col :span="24">
              <el-form-item label="个性名片">
                <el-input
                  v-model="userForm.profile_signature"
                  maxlength="255"
                  show-word-limit
                  placeholder="例如：专注抗体工程与免疫效价数据"
                />
              </el-form-item>
            </el-col>
          </el-row>
        </div>

        <div class="dialog-section">
          <div class="dialog-section-title">角色权限</div>
          <el-row :gutter="12">
            <el-col :span="18">
              <el-form-item label="角色">
                <el-select
                  v-model="userForm.role_ids"
                  clearable
                  filterable
                  multiple
                  placeholder="搜索或选择角色"
                  style="width: 100%"
                >
                  <el-option
                    v-for="role in rolesWithId"
                    :key="role.id"
                    :label="role.name"
                    :value="role.id"
                  />
                </el-select>
              </el-form-item>
            </el-col>
            <el-col :span="6">
              <el-form-item label="超级管理员">
                <el-switch v-model="userForm.is_superuser" :disabled="!canManageSuperuser" />
              </el-form-item>
            </el-col>
          </el-row>
        </div>

        <div v-if="userForm.id" class="dialog-section danger-section">
          <div class="dialog-section-title">危险操作</div>
          <div class="danger-line">
            <div>
              <p>删除后会清理角色关系和个人权限覆盖，操作会记录到日志。</p>
            </div>
            <el-button :loading="saving" type="danger" @click="deleteUser">
              删除账号
            </el-button>
          </div>
        </div>
      </el-form>
      <template #footer>
        <div class="dialog-footer-line">
          <span></span>
          <el-space>
            <el-button @click="userDialogVisible = false">取消</el-button>
            <el-button :loading="saving" type="primary" @click="saveUser">
              保存
            </el-button>
          </el-space>
        </div>
      </template>
    </el-dialog>

    <el-dialog
      v-model="passwordDialogVisible"
      :title="`账号密码 - ${selectedPasswordUser?.display_name || selectedPasswordUser?.username || ''}`"
      width="560px"
    >
      <el-alert
        class="section-gap"
        show-icon
        title="系统不会展示原密码。这里只能设置新密码，生成的临时密码只在当前输入框中可见。"
        type="info"
      />
      <el-form label-width="90px">
        <el-form-item label="账号">
          <el-input :model-value="selectedPasswordUser?.username" disabled />
        </el-form-item>
        <el-form-item label="新密码">
          <el-input
            v-model="userPasswordForm.new_password"
            placeholder="输入新密码，至少 6 位"
            show-password
            type="password"
          >
            <template #append>
              <el-button @click="fillResetPassword">生成临时密码</el-button>
            </template>
          </el-input>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="passwordDialogVisible = false">取消</el-button>
        <el-button
          :disabled="userPasswordForm.new_password.length < 6"
          :loading="saving"
          type="warning"
          @click="resetCurrentUserPassword"
        >
          重置密码
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="batchRoleDialogVisible" title="批量设置角色" width="560px">
      <el-alert
        class="section-gap"
        show-icon
        :title="`已选择 ${selectedUserRows.length} 个用户`"
        type="info"
      />
      <el-form :model="batchRoleForm" label-width="100px">
        <el-form-item label="处理方式">
          <el-select v-model="batchRoleForm.mode" style="width: 100%">
            <el-option label="覆盖原有角色" value="replace" />
            <el-option label="追加到原有角色" value="append" />
          </el-select>
        </el-form-item>
        <el-form-item label="角色">
          <el-select
            v-model="batchRoleForm.role_ids"
            clearable
            filterable
            multiple
            placeholder="搜索或选择角色"
            style="width: 100%"
          >
            <el-option
              v-for="role in rolesWithId"
              :key="role.id"
              :label="role.name"
              :value="role.id"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="batchRoleDialogVisible = false">取消</el-button>
        <el-button :loading="saving" type="primary" @click="saveBatchRoles">
          保存
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="roleDialogVisible" align-center title="角色权限" width="920px">
      <el-form :model="roleForm" label-width="82px">
        <div class="dialog-section dialog-section--compact">
          <div class="dialog-section-title">角色信息</div>
          <el-row :gutter="12">
            <el-col :span="9">
              <el-form-item label="角色名称">
                <el-input v-model="roleForm.name" />
              </el-form-item>
            </el-col>
            <el-col :span="9">
              <el-form-item label="角色编码">
                <el-input v-model="roleForm.code" :disabled="Boolean(roleForm.id)" />
              </el-form-item>
            </el-col>
            <el-col :span="6">
              <el-form-item label="状态">
                <el-select v-model="roleForm.status" style="width: 100%">
                  <el-option label="启用" value="active" />
                  <el-option label="禁用" value="disabled" />
                </el-select>
              </el-form-item>
            </el-col>
            <el-col :span="24">
              <el-form-item label="职责说明">
                <el-input v-model="roleForm.description" placeholder="简明描述该角色适用的业务岗位与职责" />
              </el-form-item>
            </el-col>
          </el-row>
        </div>

        <div class="dialog-section dialog-section--list">
          <div class="section-header-bar">
            <div class="section-header-meta">
              <span class="dialog-section-title dialog-section-title--inline">关联权限包</span>
              <el-tag effect="plain" size="small" type="primary">
                已选 {{ (roleForm.bundle_codes || []).length }} 个包
              </el-tag>
              <el-tag effect="plain" size="small" type="success">
                生效 {{ getEffectiveRolePermissionCodes(roleForm).length }} 项权限
              </el-tag>
            </div>
            <el-button
              v-if="roleForm.bundle_codes?.length"
              link
              type="danger"
              @click="resetRolePermissions"
            >
              清空已选
            </el-button>
          </div>

          <div class="permission-toolbar">
            <el-input
              v-model="roleBundleKeyword"
              clearable
              placeholder="搜索权限包名称、编码或职责说明"
            />
            <el-radio-group v-model="roleBundleViewFilter">
              <el-radio-button value="all">全部</el-radio-button>
              <el-radio-button value="selected">
                已选 ({{ (roleForm.bundle_codes || []).length }})
              </el-radio-button>
            </el-radio-group>
          </div>

          <div class="role-bundle-scroll">
            <el-empty v-if="!filteredGroupedPermissionBundles.length" description="没有匹配的权限包" />
            <div
              v-for="group in filteredGroupedPermissionBundles"
              v-else
              :key="group.code"
              class="bundle-group"
            >
              <div class="bundle-group-header">
                <span class="bundle-group-title">{{ group.name }}</span>
                <span class="permission-module-count">
                  已选 {{ group.selectedCount }}/{{ group.totalCount }}
                </span>
              </div>
              <el-checkbox-group v-model="roleForm.bundle_codes" class="bundle-card-grid">
                <el-checkbox
                  v-for="bundle in group.items"
                  :key="bundle.code"
                  :label="bundle.code"
                  class="bundle-card"
                >
                  <div class="bundle-card-main">
                    <div class="bundle-card-head">
                      <strong>{{ bundle.name }}</strong>
                      <span class="bundle-card-count">{{ bundle.permission_codes.length }} 项</span>
                    </div>
                    <p>{{ bundle.description || '—' }}</p>
                  </div>
                </el-checkbox>
              </el-checkbox-group>
            </div>
          </div>
        </div>
      </el-form>
      <template #footer>
        <div class="dialog-footer-line">
          <el-button v-if="roleForm.id" :loading="saving" type="danger" @click="deleteRole">
            删除角色
          </el-button>
          <span v-else />
          <el-space>
            <el-button @click="roleDialogVisible = false">取消</el-button>
            <el-button :loading="saving" type="primary" @click="saveRole">
              保存
            </el-button>
          </el-space>
        </div>
      </template>
    </el-dialog>

    <el-dialog v-model="bundleDialogVisible" align-center title="权限包" width="960px">
      <el-form :model="bundleForm" label-width="92px">
        <div class="dialog-section dialog-section--compact">
          <div class="dialog-section-title">权限包信息</div>
          <el-row :gutter="12">
            <el-col :span="12">
              <el-form-item label="权限包名称">
                <el-input v-model="bundleForm.name" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="权限包编码">
                <el-input v-model="bundleForm.code" :disabled="Boolean(bundleForm.id)" />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="业务模块">
                <el-select v-model="bundleForm.module" style="width: 100%">
                  <el-option
                    v-for="item in BUNDLE_MODULE_OPTIONS"
                    :key="item.value"
                    :label="item.label"
                    :value="item.value"
                  />
                </el-select>
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="状态">
                <el-select v-model="bundleForm.status" style="width: 100%">
                  <el-option label="启用" value="active" />
                  <el-option label="禁用" value="disabled" />
                </el-select>
              </el-form-item>
            </el-col>
            <el-col :span="24">
              <el-form-item label="功能说明">
                <el-input v-model="bundleForm.description" placeholder="简明描述该权限包覆盖的页面与操作职责" />
              </el-form-item>
            </el-col>
          </el-row>
        </div>

        <div class="dialog-section dialog-section--list">
          <div class="section-header-bar">
            <div class="section-header-meta">
              <span class="dialog-section-title dialog-section-title--inline">包含权限点</span>
              <el-tag effect="plain" size="small" type="primary">
                已选 {{ bundleForm.permission_codes.length }} 项
              </el-tag>
            </div>
            <el-space :size="12">
              <el-button
                v-if="bundlePermissionGroups.length"
                link
                type="primary"
                @click="bundlePermissionOpen = nextCollapseKeys(bundlePermissionOpen, bundlePermissionGroups)"
              >
                {{ bundlePermissionOpen.length >= bundlePermissionGroups.length ? '全部收起' : '全部展开' }}
              </el-button>
              <el-button
                v-if="bundleForm.permission_codes.length"
                link
                type="danger"
                @click="bundleForm.permission_codes = []"
              >
                清空已选
              </el-button>
            </el-space>
          </div>

          <div class="permission-groups">
            <div class="permission-toolbar">
              <el-input
                v-model="bundlePermissionKeyword"
                clearable
                placeholder="搜索权限名称、页面或权限码"
              />
              <el-radio-group v-model="bundleViewFilter">
                <el-radio-button value="all">全部</el-radio-button>
                <el-radio-button value="selected">
                  已选 ({{ bundleForm.permission_codes.length }})
                </el-radio-button>
              </el-radio-group>
            </div>
            <div class="bundle-permission-scroll">
              <el-empty v-if="!bundlePermissionGroups.length" description="没有匹配的权限点" />
              <el-collapse v-else v-model="bundlePermissionOpen" class="permission-collapse">
                <el-collapse-item
                  v-for="group in bundlePermissionGroups"
                  :key="group.code"
                  :name="group.code"
                >
                  <template #title>
                    <span class="permission-module-title">{{ group.name }}</span>
                    <span class="permission-module-count">
                      已选 {{ selectedPermissionCount(group, bundleForm.permission_codes) }}/{{ group.count }}
                    </span>
                  </template>
                  <div v-for="page in group.pages" :key="page.name" class="permission-group">
                    <div class="permission-group-header">
                      <span class="permission-group-title">{{ page.name }}</span>
                      <el-space :size="8">
                        <el-button
                          link
                          size="small"
                          type="primary"
                          @click="selectPagePermissionsInBundle(page.items, true)"
                        >
                          全选
                        </el-button>
                        <el-button
                          link
                          size="small"
                          @click="selectPagePermissionsInBundle(page.items, false)"
                        >
                          清空
                        </el-button>
                      </el-space>
                    </div>
                    <el-checkbox-group v-model="bundleForm.permission_codes" class="permission-check-grid">
                      <el-checkbox
                        v-for="permission in page.items"
                        :key="permission.code"
                        :disabled="Boolean(permission.bundle_forbidden)"
                        :label="permission.code"
                      >
                        <span>{{ permission.name }}</span>
                        <el-tag
                          v-if="permission.bundle_forbidden"
                          class="permission-inline-tag"
                          size="small"
                          type="warning"
                        >
                          仅个人特批
                        </el-tag>
                        <el-tag
                          v-else-if="permission.type === 'page'"
                          class="permission-inline-tag"
                          size="small"
                          type="info"
                        >
                          页面
                        </el-tag>
                        <el-tag
                          v-else-if="permission.type === 'data'"
                          class="permission-inline-tag"
                          size="small"
                        >
                          范围
                        </el-tag>
                      </el-checkbox>
                    </el-checkbox-group>
                  </div>
                </el-collapse-item>
              </el-collapse>
            </div>
          </div>
        </div>
      </el-form>
      <template #footer>
        <div class="dialog-footer-line">
          <el-button v-if="bundleForm.id" :loading="saving" type="danger" @click="deleteBundle">
            删除权限包
          </el-button>
          <span v-else />
          <el-space>
            <el-button @click="bundleDialogVisible = false">取消</el-button>
            <el-button :loading="saving" type="primary" @click="saveBundle">
              保存
            </el-button>
          </el-space>
        </div>
      </template>
    </el-dialog>

    <el-dialog
      v-model="overrideDialogVisible"
      align-center
      :title="`个人权限特批 - ${selectedOverrideUser?.display_name || selectedOverrideUser?.username || ''}`"
      width="1020px"
    >
      <div class="override-summary-bar section-gap">
        <div>
          <strong>当前角色：</strong>
          <span>{{ formatRoleNames(userOverrideData?.user?.role_ids ?? selectedOverrideUser?.role_ids) || '未分配角色' }}</span>
        </div>
        <el-space :size="10">
          <el-tag size="small" type="success">允许 {{ overrideForm.allow_codes.length }} 项</el-tag>
          <el-tag size="small" type="danger">拒绝 {{ overrideForm.deny_codes.length }} 项</el-tag>
          <el-tag size="small" type="info">最终生效 {{ overrideEffectiveCount }} 项</el-tag>
          <el-button
            v-if="overrideForm.allow_codes.length || overrideForm.deny_codes.length"
            link
            size="small"
            type="danger"
            @click="clearAllOverrides"
          >
            清空特批
          </el-button>
        </el-space>
      </div>
      <el-form class="override-reason-form" label-width="76px">
        <el-form-item label="特批说明">
          <el-input
            v-model="overrideForm.reason"
            clearable
            :placeholder="
              hasDistinctOverrideReasons
                ? '本次新增或调整原因（留空则保留各项原有说明）'
                : '填写特批原因，便于后续审计追溯'
            "
          />
        </el-form-item>
      </el-form>
      <div v-loading="overrideLoading" class="override-permission-groups">
        <div class="permission-toolbar">
          <el-input
            v-model="overridePermissionKeyword"
            clearable
            placeholder="搜索权限名称、页面或权限码"
          />
          <el-radio-group v-model="overrideViewFilter">
            <el-radio-button value="all">全部</el-radio-button>
            <el-radio-button value="overridden">
              已特批 ({{ overrideForm.allow_codes.length + overrideForm.deny_codes.length }})
            </el-radio-button>
            <el-radio-button value="effective">
              已生效 ({{ overrideEffectiveCount }})
            </el-radio-button>
          </el-radio-group>
          <el-button
            v-if="overridePermissionGroups.length"
            link
            type="primary"
            @click="overridePermissionOpen = nextCollapseKeys(overridePermissionOpen, overridePermissionGroups)"
          >
            {{ overridePermissionOpen.length >= overridePermissionGroups.length ? '全部收起' : '全部展开' }}
          </el-button>
        </div>
        <div class="override-permission-scroll">
          <el-empty v-if="!overridePermissionGroups.length" description="没有匹配的权限点" />
          <el-collapse v-else v-model="overridePermissionOpen" class="permission-collapse">
          <el-collapse-item
            v-for="group in overridePermissionGroups"
            :key="group.code"
            :name="group.code"
          >
            <template #title>
              <span class="permission-module-title">{{ group.name }}</span>
              <span class="permission-module-count">{{ group.count }} 项</span>
            </template>
            <div
              v-for="page in group.pages"
              :key="page.name"
              class="permission-table-group"
            >
              <div class="permission-table-title">{{ page.name }}</div>
              <el-table :data="page.items" border size="small" stripe>
                <el-table-column label="权限名称" min-width="170">
                  <template #default="{ row }">
                    <span>{{ row.name }}</span>
                    <el-tag
                      v-if="row.bundle_forbidden"
                      class="permission-inline-tag"
                      size="small"
                      type="warning"
                    >
                      超管特批
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column prop="type_name" label="类型" width="90" />
                <el-table-column prop="code" label="权限码" min-width="210" show-overflow-tooltip />
                <el-table-column label="角色含" width="76">
                  <template #default="{ row }">
                    <el-tag size="small" :type="row.from_role ? 'success' : 'info'">
                      {{ row.from_role ? '是' : '否' }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="额外允许" width="84">
                  <template #default="{ row }">
                    <el-checkbox
                      :disabled="Boolean(row.bundle_forbidden) && !canManageSuperuser"
                      :model-value="row.is_allowed"
                      @change="(checked) => toggleOverridePermission(row.code, 'allow', Boolean(checked))"
                    />
                  </template>
                </el-table-column>
                <el-table-column label="明确拒绝" width="84">
                  <template #default="{ row }">
                    <el-checkbox
                      :disabled="Boolean(row.bundle_forbidden) && !canManageSuperuser"
                      :model-value="row.is_denied"
                      @change="(checked) => toggleOverridePermission(row.code, 'deny', Boolean(checked))"
                    />
                  </template>
                </el-table-column>
                <el-table-column label="最终生效" width="84">
                  <template #default="{ row }">
                    <el-tag size="small" :type="row.is_effective ? 'success' : 'info'">
                      {{ row.is_effective ? '是' : '否' }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="原备注" min-width="140" show-overflow-tooltip>
                  <template #default="{ row }">
                    <span :class="{ 'muted-cell': !row.override_reason }">
                      {{ row.override_reason || '-' }}
                    </span>
                  </template>
                </el-table-column>
              </el-table>
            </div>
          </el-collapse-item>
        </el-collapse>
        </div>
      </div>
      <template #footer>
        <el-button @click="overrideDialogVisible = false">取消</el-button>
        <el-button :loading="saving" type="primary" @click="saveUserOverrides">
          保存个人权限
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.system-page {
  padding: var(--list-page-padding);
  background: var(--list-page-bg);
  min-height: 100%;
}

.system-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: var(--list-surface-padding-y) var(--list-surface-padding-x);
  margin-bottom: var(--list-page-gap);
  background: var(--list-surface-bg);
  border: var(--list-surface-border);
  border-radius: var(--list-surface-radius);
  box-shadow: var(--list-surface-shadow);
}

.system-header h2 {
  margin: 0;
  color: #1f2937;
  font-size: var(--list-page-title-size);
  font-weight: var(--list-page-title-weight);
}

.system-header p {
  margin: 4px 0 0;
  color: var(--list-page-subtitle-color);
  font-size: var(--list-page-subtitle-size);
  font-weight: var(--list-page-subtitle-weight);
}

.summary-row {
  margin-bottom: 12px;
}

.summary-card {
  margin-bottom: 12px;
  border-radius: var(--list-surface-radius);
}

.summary-card :deep(.el-card__body) {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 16px;
}

.summary-card span {
  color: #64748b;
}

.summary-card strong {
  color: #1f2937;
  font-size: 24px;
}

.main-card {
  border-radius: var(--list-surface-radius);
}

.section-gap {
  margin-bottom: 12px;
}

.audit-detail__meta {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 20px;
  padding: 12px;
  margin-bottom: 14px;
  background: var(--el-fill-color-light);
  border-radius: 8px;
}

.audit-detail {
  max-height: min(70vh, 720px);
  overflow: auto;
  padding-right: 4px;
}

.audit-entity + .audit-entity {
  margin-top: 18px;
}

.audit-entity__header {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 8px;
}

.audit-entity__header span:last-child {
  color: var(--el-text-color-secondary);
}

.audit-entity__more {
  display: flex;
  justify-content: center;
  margin-top: 8px;
}

.dialog-section {
  padding: 14px 14px 2px;
  margin-bottom: 12px;
  background: var(--el-fill-color-extra-light);
  border: 1px solid var(--el-border-color-extra-light);
  border-radius: var(--list-mid-radius);
}

.dialog-section--compact :deep(.el-form-item) {
  margin-bottom: 12px;
}

.dialog-section--list {
  padding: 12px 14px;
  margin-bottom: 0;
}

.dialog-section-title {
  margin-bottom: 12px;
  color: #334155;
  font-weight: 700;
}

.dialog-section-title--inline {
  margin-bottom: 0;
}

.section-header-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.section-header-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.inline-actions {
  display: flex;
  justify-content: flex-end;
  margin: -2px 0 10px;
}

.danger-section {
  background: #fff7f7;
  border-color: var(--el-color-danger-light-7);
}

.danger-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding-bottom: 12px;
}

.danger-line strong {
  color: #991b1b;
}

.danger-line p {
  margin: 4px 0 0;
  color: #64748b;
  font-size: 13px;
}

.table-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.filter-line {
  display: flex;
  flex: 1 1 auto;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.filter-line > :not(.filter-line-keep) {
  flex: 0 1 var(--filter-size);
  width: var(--filter-size);
  max-width: var(--filter-size);
  min-width: 72px;
}

.filter-line > .filter-line-keep,
.filter-actions {
  flex: 0 0 auto;
}

.filter-line > :not(.filter-line-keep) :deep(.el-input__wrapper),
.filter-line > :not(.filter-line-keep) :deep(.el-select__wrapper) {
  min-width: 0;
}

.hint-text {
  color: #64748b;
  font-size: 13px;
}

.role-bundle-scroll {
  height: 390px;
  max-height: 48vh;
  padding-right: 4px;
  overflow-y: auto;
}

.bundle-group {
  padding: 10px 12px;
  margin-bottom: 10px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--list-mid-radius);
}

.bundle-group:last-child {
  margin-bottom: 0;
}

.bundle-group-header {
  display: flex;
  align-items: center;
  margin-bottom: 8px;
}

.bundle-group-title {
  margin-bottom: 0;
  color: #334155;
  font-size: 13.5px;
  font-weight: 700;
}

.bundle-card-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.bundle-card {
  display: flex;
  align-items: flex-start;
  width: 100%;
  height: auto;
  padding: 9px 12px;
  margin: 0;
  white-space: normal;
  background: var(--el-fill-color-blank);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--list-mid-radius);
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease;
}

.bundle-card:hover {
  border-color: var(--el-color-primary-light-5);
}

.bundle-card.is-checked {
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-5);
}

.bundle-card :deep(.el-checkbox__input) {
  margin-top: 3px;
}

.bundle-card :deep(.el-checkbox__label) {
  flex: 1 1 auto;
  min-width: 0;
  padding-left: 8px;
  white-space: normal;
}

.bundle-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.bundle-card-head strong {
  color: var(--el-text-color-primary);
  font-size: 13.5px;
  line-height: 1.35;
}

.bundle-card-count {
  flex: 0 0 auto;
  padding: 1px 7px;
  color: var(--el-color-primary);
  font-size: 12px;
  font-weight: 500;
  line-height: 18px;
  background: var(--el-color-primary-light-9);
  border-radius: 999px;
}

.bundle-card.is-checked .bundle-card-count {
  background: var(--el-bg-color);
}

.bundle-card-main p {
  margin: 4px 0 0;
  color: #64748b;
  font-size: 12.5px;
  line-height: 1.4;
}

.permission-hint {
  margin-bottom: 10px;
}

.permission-table-group {
  padding: 12px;
  margin-bottom: 12px;
  background: var(--el-fill-color-extra-light);
  border: 1px solid var(--el-border-color-extra-light);
  border-radius: var(--list-mid-radius);
}

.permission-table-group:last-child {
  margin-bottom: 0;
}

.permission-table-title {
  margin-bottom: 10px;
  color: #334155;
  font-weight: 700;
}

.override-reason-form :deep(.el-form-item) {
  margin-bottom: 10px;
}

.override-permission-groups {
  display: flex;
  flex-direction: column;
}

.override-permission-scroll {
  height: 410px;
  max-height: 50vh;
  padding-right: 4px;
  overflow-y: auto;
}

.bundle-permission-scroll {
  height: 370px;
  max-height: 45vh;
  padding-right: 4px;
  overflow-y: auto;
}

.permission-groups {
  display: flex;
  flex-direction: column;
  width: 100%;
}

.permission-group {
  padding: 10px 12px;
  margin-bottom: 8px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--list-mid-radius);
}

.permission-group:last-child {
  margin-bottom: 0;
}

.permission-group-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
}

.permission-group-title {
  color: #334155;
  font-weight: 700;
}

.permission-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}

.permission-toolbar > .el-input {
  flex: 1 1 240px;
  width: auto;
  min-width: 180px;
}

.permission-toolbar > :not(.el-input) {
  flex: 0 0 auto;
  white-space: nowrap;
}

.permission-toolbar :deep(.el-radio-group) {
  flex-wrap: nowrap;
  white-space: nowrap;
}

.permission-inline-tag {
  margin-left: 6px;
  vertical-align: middle;
}

.override-summary-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
  padding: 10px 14px;
  font-size: 13px;
  background: var(--el-fill-color-extra-light);
  border: 1px solid var(--el-border-color-extra-light);
  border-radius: var(--list-mid-radius);
}

.muted-cell {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.row-actions {
  display: inline-flex;
  align-items: center;
  gap: 12px;
  white-space: nowrap;
}

.row-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.primary-name {
  font-weight: 500;
  color: var(--el-text-color-primary);
}

.code-cell {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12.5px;
  color: var(--el-text-color-secondary);
}

.inline-tag-list {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.sort-actions {
  justify-content: center;
}

.sort-btn-square {
  width: 28px;
  min-width: 28px;
  height: 28px;
  padding: 0;
}

.permission-search {
  margin-bottom: 10px;
}

.permission-collapse {
  background: transparent;
  border-top: none;
  border-bottom: none;
}

.permission-collapse :deep(.el-collapse-item__header),
.permission-collapse :deep(.el-collapse-item__wrap) {
  background: transparent;
  border-bottom-color: var(--el-border-color-lighter);
}

.permission-collapse :deep(.el-collapse-item__content) {
  padding-bottom: 10px;
}

.permission-collapse :deep(.el-collapse-item__header) {
  height: 40px;
  background: transparent;
}

.permission-module-title {
  color: #334155;
  font-weight: 700;
}

.permission-module-count {
  margin-left: 8px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  font-weight: 400;
}

.permission-check-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px 14px;
}

.permission-group :deep(.el-checkbox) {
  min-width: 0;
  height: auto;
  margin-right: 0;
  white-space: normal;
  align-items: center;
}

.permission-group :deep(.el-checkbox__label) {
  line-height: 1.4;
  white-space: normal;
}

.pagination-line {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}

.dialog-footer-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

html.dark .system-header h2,
html.dark .summary-card strong {
  color: var(--el-text-color-primary);
}

html.dark .summary-card span,
html.dark .danger-line p,
html.dark .hint-text,
html.dark .bundle-card-main p {
  color: var(--el-text-color-secondary);
}

html.dark .dialog-section-title,
html.dark .bundle-group-title,
html.dark .permission-table-title,
html.dark .permission-group-title,
html.dark .permission-module-title {
  color: var(--el-text-color-primary);
}

html.dark .danger-section {
  background: var(--el-color-danger-light-9);
}

html.dark .danger-line strong {
  color: var(--el-color-danger);
}

html.dark .bundle-card-count {
  color: var(--el-color-primary);
}
</style>
