import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { runInNewContext } from 'node:vm'

import * as Vue from 'vue'
import { compileScript, parse } from 'vue/compiler-sfc'
import * as Router from 'vue-router'

import { cleanFieldValue } from '../../../components/workbench/fieldSchema.js'
import workbenchDrawerMixin, { useDrawerRouteGuard } from '../../../components/workbench/workbenchDrawerMixin.js'
import * as columns from './detectionColumns.js'
import { groupDetectionFiles } from './detectionFiles.js'

// 真实 RouterView、KeepAlive 高阶包装层与 KeepAlive；不挂载表格、不触发页面接口。
const renderer = Vue.createRenderer({
  createElement: () => ({ contains: () => false }),
  createText: () => ({}),
  createComment: () => ({}),
  insert(node, parent) { node.parent = parent },
  remove(node) { node.parent = null },
  parentNode: (node) => node.parent,
  nextSibling: () => null,
  patchProp() {},
  setText() {},
  setElementText() {},
})

function loadOptions(filename, services = {}) {
  const source = readFileSync(new URL(filename, import.meta.url), 'utf8')
  const { descriptor } = parse(source, { filename })
  assert.deepEqual(descriptor.errors || [], [])
  const { scriptAst } = compileScript(descriptor, { id: filename })
  const imports = scriptAst.filter((node) => node.type === 'ImportDeclaration')
  const bindings = Object.fromEntries(imports.flatMap((node) => node.specifiers.map(({ local }) => [local.name, {}])))
  const code = descriptor.script.content.slice(imports.at(-1).end).replace('export default', 'const page =')
  return {
    descriptor,
    options: runInNewContext(`${code}\npage`, {
      ...bindings,
      ...Vue,
      ...Router,
      ...columns,
      Blob,
      cleanFieldValue,
      workbenchDrawerMixin,
      useDrawerRouteGuard,
      groupDetectionFiles,
      useUserStore: () => ({ userInfo: { realName: '甲', accessCodes: ['molecular.total_admin'] } }),
      useAccessStore: () => ({ accessCodes: [] }),
      hasAccessCode: () => true,
      canManageModule: () => true,
      isUnauthorizedError: () => false,
      ElMessage: { success() {}, info() {}, warning() {} },
      notifyApiError(error) { throw error },
      ...services,
    }),
  }
}

const sampleRow = (overrides = {}) => ({
  id: 1,
  detection_order_id: 'DET-261215-000001',
  project_code: 'PRJ-LONG-2026-0001',
  target_name: 'Human CD3E & CD20 bispecific target antigen with long descriptive name',
  status: '进行中',
  conclusion: '',
  synthesis_order_id: '',
  source_status: '待检测',
  species: null,
  remark: '旧备注',
  files: [],
  pcr_rows: [],
  ...overrides,
})

async function mountDetectionList(t, services = {}, childRefs = {}) {
  const prevDoc = globalThis.document
  const prevHtml = globalThis.HTMLElement
  const prevInput = globalThis.HTMLInputElement
  globalThis.document = { activeElement: null, addEventListener() {}, removeEventListener() {} }
  globalThis.HTMLElement = class {}
  globalThis.HTMLInputElement = class {}
  t.after(() => {
    if (prevDoc === undefined) delete globalThis.document
    else globalThis.document = prevDoc
    if (prevHtml === undefined) delete globalThis.HTMLElement
    else globalThis.HTMLElement = prevHtml
    if (prevInput === undefined) delete globalThis.HTMLInputElement
    else globalThis.HTMLInputElement = prevInput
  })
  const notices = []
  const { options } = loadOptions('DetectionSynthesisList.vue', {
    ElMessage: { success() {}, info() {}, warning: (text) => notices.push(text) },
    notifyApiError: (error) => notices.push(error?.message || 'err'),
    ...services,
  })
  const productRef = {
    editing: false,
    saving: false,
    uploading: '',
    orderFileUploading: false,
    isDirty: () => false,
    confirmDiscardChanges: async () => true,
    resetForClose() {},
    ...childRefs.product,
  }
  const filesRef = { busy: false, resetState() {}, ...childRefs.orderFiles }
  const StubProduct = {
    data: () => ({
      editing: productRef.editing,
      saving: productRef.saving,
      uploading: productRef.uploading,
      orderFileUploading: productRef.orderFileUploading,
    }),
    methods: {
      isDirty() { return productRef.isDirty() },
      confirmDiscardChanges(...args) { return productRef.confirmDiscardChanges(...args) },
      resetForClose() { productRef.resetForClose() },
    },
    render: () => Vue.h('div'),
  }
  const StubFiles = {
    data: () => ({ busy: filesRef.busy }),
    methods: { resetState() { filesRef.resetState() } },
    render: () => Vue.h('div'),
  }
  let page
  const component = {
    ...options,
    components: {},
    mixins: [{
      data: () => ({
        ...workbenchDrawerMixin.data(),
        pendingSheetOps: new Set(),
        sheetEditOriginal: null,
        tabDataFetchedAt: 0,
      }),
      computed: {
        ...workbenchDrawerMixin.computed,
      },
      methods: {
        ...workbenchDrawerMixin.methods,
        normalizeDrawerValue: () => true,
        rowSavePayload(row, keys) {
          const payload = { id: row.id }
          for (const key of keys) payload[key] = row[key]
          return payload
        },
        cloneSheetValue: (value) => value,
        sheetEditRecordFor: () => null,
        flushPendingSheetEdits: async () => true,
        closeHeaderMenu() {},
        isListDataStale: () => false,
      },
    }],
    methods: {
      ...options.methods,
      getList() {},
    },
    created() {
      page = this
      this.list = [sampleRow()]
      this.acceptListRows()
      this.listQuery = { ...this.listQuery, keyword: '保留条件', page: 3 }
      this.tabDataFetchedAt = Date.now()
      this.listLoaded = true
    },
    render: () => Vue.h('article', [
      Vue.h(StubProduct, { ref: 'product' }),
      Vue.h(StubFiles, { ref: 'orderFiles' }),
    ]),
  }
  const away = { name: 'OtherPage', path: '/other', component: { render: () => Vue.h('aside') } }
  const router = Router.createRouter({
    history: Router.createMemoryHistory(),
    routes: [
      // 模拟 accessible.ts 对 meta.keepAlive 路由包的高阶组件。
      { name: 'DetectionSynthesis', path: '/molecular-cell/detection-synthesis', component: { name: 'DetectionSynthesis', render: () => Vue.h(component) } },
      away,
    ],
  })
  const app = renderer.createApp({
    render: () => Vue.h(Router.RouterView, null, {
      default: ({ Component, route }) => Vue.h(Vue.KeepAlive, null, () => (
        Vue.cloneVNode(Component, { key: route.name })
      )),
    }),
  })
  app.use(router)
  await router.push({ name: 'DetectionSynthesis' })
  app.mount({})
  t.after(() => app.unmount())
  return { page, router, away: away.name, notices, productRef, filesRef }
}

async function mountOrderDrawerHost(t, services = {}) {
  const notices = []
  const { options } = loadOptions('DetectionOrderDrawer.vue', {
    ElMessage: { success() {}, info() {}, warning: (text) => notices.push(text) },
    notifyApiError: (error) => notices.push(error?.message || 'err'),
    ...services,
  })
  let drawer
  let host
  const DrawerStub = {
    ...options,
    components: {},
    created() { drawer = this },
    render: () => Vue.h('section'),
  }
  const Host = {
    data: () => ({ visible: false, orderId: 0 }),
    created() { host = this },
    render() {
      return Vue.h(DrawerStub, {
        modelValue: this.visible,
        orderId: this.orderId,
        canEdit: true,
        canManage: true,
        'onUpdate:modelValue': (value) => { this.visible = value },
      })
    },
  }
  const away = { name: 'OtherPage', path: '/other', component: { render: () => Vue.h('aside') } }
  const router = Router.createRouter({
    history: Router.createMemoryHistory(),
    routes: [
      { name: 'DiscoveryWorkbench', path: '/discovery/workbench', component: { name: 'DiscoveryWorkbench', render: () => Vue.h(Host) } },
      away,
    ],
  })
  const app = renderer.createApp({
    render: () => Vue.h(Router.RouterView, null, {
      default: ({ Component, route }) => Vue.h(Vue.KeepAlive, null, () => (
        Vue.cloneVNode(Component, { key: route.name })
      )),
    }),
  })
  app.use(router)
  await router.push({ name: 'DiscoveryWorkbench' })
  app.mount({})
  t.after(() => app.unmount())
  return { host, drawer, router, away: away.name, notices }
}

test('抽屉标题、副标题与版式校准：短标识优先、去重、长值分开呈现', () => {
  const row = sampleRow({ status: '已合成', conclusion: '合成质粒', synthesis_order_id: 'SYN-261215-0001' })
  assert.equal(columns.detectionOrderTitle(row), 'DET-261215-000001')
  assert.equal(columns.detectionOrderMeta(row, 'DET-261215-000001'), '已合成 · 合成质粒 · SYN-261215-0001')
  assert.equal(columns.detectionOrderMeta({ status: '', conclusion: '结题', synthesis_order_id: '结题' }), '结题')
  assert.equal(columns.detectionOrderMeta(sampleRow({ source_status: '检测中' }), 'DET-261215-000001'), '进行中')

  // 检测单号只在标题显示，不在正文来源分组重复；列表长值占整行。列表来源仍有进度。
  const allFields = columns.DETECTION_DRAWER_SECTIONS.flatMap((section) => section.fields)
  assert.equal(allFields.some((item) => item.key === 'detection_order_id'), false)
  assert.equal(allFields.some((item) => item.key === 'source_status'), true)
  for (const wideKey of ['target_name', 'target_codes', 'plate_nos', 'source_discovery_id']) {
    assert.equal(allFields.find((item) => item.key === wideKey)?.wide, true, `${wideKey} 应占整行`)
  }
  for (const hidden of ['species', 'synthesis_subtype', 'project_abbr', 'remark', 'sequence_analyst', 'test_sent_on', 'synthesis_on']) {
    assert.equal(allFields.some((item) => item.key === hidden), false, `${hidden} 不在整屏来源里`)
  }
  assert.equal(columns.DETECTION_DRAWER_SECTIONS.some((section) => section.title === '手填'), false)
  const handFill = columns.detectionListSections().find((section) => section.title === '手填')
  assert.deepEqual(handFill.fields.map((item) => item.key), [
    'species', 'synthesis_subtype', 'project_abbr', 'remark', 'sequence_analyst', 'test_sent_on', 'synthesis_on',
  ])
  assert.equal(handFill.fields.find((item) => item.key === 'remark').wide, true)
  assert.equal(columns.detectionListSections().find((section) => section.title === '来源').fields.some((item) => item.key === 'source_status'), true)
  const orderSource = columns.detectionOrderSections().find((section) => section.title === '来源')
  assert.deepEqual(orderSource.fields.map((item) => item.key), [
    'source_transfection_order_id',
    'project_code',
    'target_name',
    'target_codes',
    'transfection_type',
    'instrument_on',
    'pm',
    'mouse_strain',
    'plate_nos',
    'source_discovery_id',
  ])
  assert.equal(orderSource.fields[0].wide, true)
  assert.equal(orderSource.fields.slice(1).every((item) => !item.wide), true)
  assert.equal(orderSource.fields.some((item) => item.key === 'source_status'), false)
  assert.equal(columns.detectionOrderSections().some((section) => section.title === '手填'), false)
  assert.equal(columns.WORKBENCH_COLUMNS.some((column) => column.key === 'source_status'), true)
  assert.equal(columns.SHEET_COLUMNS.some((column) => column.key === 'source_status'), true)
  assert.equal(columns.WORKBENCH_COLUMNS.some((column) => column.key === 'status'), false)
  assert.equal(columns.SHEET_COLUMNS.some((column) => column.key === 'status'), false)
  assert.deepEqual(columns.MANUAL_PROGRESS_OPTIONS, ['待检测', '检测中', '检测完成'])

  // 产物实验详情：compact-detail 头部无蓝杠，短标识为标题，长靶点/项目编号分开呈现。
  assert.equal(columns.productDrawerTitle(row), 'DET-261215-000001')
  assert.equal(columns.productDrawerMeta(row), '产物实验详情')
  assert.equal(columns.productDrawerMeta({ detection_order_id: '' }), '')

  const { descriptor: productDescriptor, options: productOptions } = loadOptions('DetectionProductDrawer.vue')
  const standalone = { ...productOptions.data(), row, embedded: false, modelValue: true, editing: false }
  for (const [key, getter] of Object.entries(productOptions.computed)) {
    Object.defineProperty(standalone, key, { get: getter.bind(standalone) })
  }
  assert.equal(standalone.drawerTitle, 'DET-261215-000001')
  assert.equal(standalone.drawerMeta, '产物实验详情')
  assert.equal(standalone.targetDisplay, row.target_name)
  assert.equal(standalone.projectDisplay, 'PRJ-LONG-2026-0001')
  assert.equal(standalone.shellBind.showClose, false)
  assert.match(standalone.shellBind.class, /is-compact-detail/)
  assert.equal(standalone.shellBind.modalClass, 'workbench-drawer-overlay')
  standalone.editing = true
  assert.equal(standalone.shellBind.modal, true)
  assert.equal(standalone.shellBind.modalClass, 'workbench-drawer-modal')
  assert.match(productDescriptor.template.content, /class="product-facts"/)
  assert.match(productDescriptor.template.content, /v-if="embedded \|\| canEdit" class="product-toolbar"/)
})

test('KeepAlive 高阶包装层：导航被取消不收起，成功切页收起全部抽屉和弹层且保留列表条件', async (t) => {
  const { page, router, away } = await mountDetectionList(t)
  page.openDrawer(page.list[0])
  page.openHandoff(page.list[0])
  page.showAdvancedOps = true

  // 模拟点击页面外侧栏/页签（$el.contains 返回 false），不应在路由守卫前提前关闭抽屉。
  page.onDocumentPointerDown({ target: {} })
  assert.equal(page.drawerVisible, true)

  // 其他路由守卫取消导航时，所有状态保持打开。
  const stop = router.beforeResolve(() => false)
  assert.ok(Router.isNavigationFailure(await router.push({ name: away })))
  assert.equal(page.drawerVisible, true)
  assert.equal(page.handoffVisible, true)
  assert.equal(page.showAdvancedOps, true)
  stop()

  // 成功切页：主详情、交接弹窗、高级操作全部收起，切回保留筛选条件且不重开旧抽屉。
  assert.equal(await router.push({ name: away }), undefined)
  assert.equal(page.drawerVisible, false)
  assert.equal(page.editingRow, null)
  assert.equal(page.handoffVisible, false)
  assert.equal(page.showAdvancedOps, false)

  await router.push({ name: 'DetectionSynthesis' })
  assert.equal(page.drawerVisible, false)
  assert.equal(page.listQuery.keyword, '保留条件')
  assert.equal(page.listQuery.page, 3)
})

test('离页前保护未保存的主详情编辑和交接草稿', async (t) => {
  let failSave = true
  const { page, router, away, notices } = await mountDetectionList(t, {
    saveDetectionOrder: async (payload) => {
      if (failSave) throw new Error('保存冲突')
      return { id: payload.id, remark: payload.remark, source_status: payload.source_status }
    },
    fetchDetectionOrder: async () => null,
  })

  // 1. 主详情字段保存失败时拦下切页，保留抽屉打开。
  page.openDrawer(page.list[0])
  page.editingRow.remark = '新备注'
  assert.ok(Router.isNavigationFailure(await router.push({ name: away })))
  assert.equal(page.drawerVisible, true)
  assert.ok(notices.some((text) => text.includes('切页')))

  // 修复后保存成功可正常切走。
  failSave = false
  assert.equal(await router.push({ name: away }), undefined)
  assert.equal(page.drawerVisible, false)
  await router.push({ name: 'DetectionSynthesis' })

  // 2. 交接弹窗改了草稿拦下切页；关闭后放行。
  page.openHandoff(page.list[0])
  page.handoffForm.synthesis_code = 'SYN-DRAFT'
  assert.ok(Router.isNavigationFailure(await router.push({ name: away })))
  page.closeHandoff()
})

test('切页后迟到的打开详情请求不能在目标页重开抽屉', async (t) => {
  const flush = Promise.withResolvers()
  const { page, router, away } = await mountDetectionList(t)
  page.flushAllEdits = () => flush.promise
  const opening = page.openDetail(page.list[0])
  page.flushAllEdits = async () => true
  assert.equal(await router.push({ name: away }), undefined)
  flush.resolve(true)
  await opening
  assert.equal(page.drawerVisible, false)
  assert.equal(page.editingRow, null)
})

test('全屏详情在 KeepAlive 宿主页切走时收起且迟到加载不重开，切回同单重开不受旧包覆盖', async (t) => {
  const firstReq = Promise.withResolvers()
  const secondReq = Promise.withResolvers()
  let calls = 0
  const { host, drawer, router, away } = await mountOrderDrawerHost(t, {
    fetchDetectionOrder: () => (++calls === 1 ? firstReq.promise : secondReq.promise),
  })

  host.orderId = 1
  host.visible = true
  await Vue.nextTick()
  assert.equal(drawer.loading, true)

  // 切走页面后，全屏抽屉收起并通知宿主同步 modelValue=false。
  assert.equal(await router.push({ name: away }), undefined)
  assert.equal(host.visible, false)
  assert.equal(drawer.order, null)
  assert.equal(drawer.loading, false)

  // 切回宿主页并重开同一张检测单（id=1），再让旧请求迟到返回，不能覆盖新详情。
  await router.push({ name: 'DiscoveryWorkbench' })
  host.orderId = 1
  host.visible = true
  await Vue.nextTick()
  firstReq.resolve(sampleRow({ id: 1, remark: '切页前旧回包' }))
  await Promise.resolve()
  assert.equal(drawer.order, null)
  assert.equal(drawer.loading, true)

  secondReq.resolve(sampleRow({ id: 1, remark: '切回后新回包' }))
  await secondReq.promise
  await Vue.nextTick()
  assert.equal(drawer.order?.remark, '切回后新回包')
  assert.equal(drawer.loading, false)
})

test('产物详情同单重开与 FACS 预览防串图：迟到预览和旧详情不得重开或覆盖新内容', async () => {
  const req1 = Promise.withResolvers()
  const req2 = Promise.withResolvers()
  const imgA = Promise.withResolvers()
  const imgB = Promise.withResolvers()
  let loadCalls = 0
  let createdUrls = 0
  const revokedUrls = []

  const { options } = loadOptions('DetectionProductDrawer.vue', {
    fetchDetectionProduct: () => (++loadCalls === 1 ? req1.promise : req2.promise),
    downloadDetectionFacs: (id) => (id === 10 ? imgA.promise : imgB.promise),
    URL: {
      createObjectURL: () => `blob:img-${++createdUrls}`,
      revokeObjectURL: (url) => revokedUrls.push(url),
    },
  })
  const vm = {
    ...options.data(),
    ...options.methods,
    modelValue: true,
    embedded: false,
    row: sampleRow({ id: 1 }),
    canEdit: true,
    $emit() {},
  }

  // 同单重开：旧加载请求迟到返回，既不覆盖新内容也不提前关掉新加载态。
  const firstLoad = vm.load()
  const secondLoad = vm.load()
  req1.resolve({ targets: [{ name: '旧同单数据' }] })
  await firstLoad
  assert.equal(vm.loading, true)
  assert.equal(vm.targets.length, 0)
  req2.resolve({ targets: [{ name: '新同单数据' }] })
  await secondLoad
  assert.equal(vm.loading, false)
  assert.equal(vm.targets[0].name, '新同单数据')

  // 同一打开会话内连续点两张 FACS 图：慢回的图 A 不能覆盖后点的图 B，也不多分配 URL。
  const previewA = vm.viewFacs({ id: 10, original_name: 'a.png', mime_type: 'image/png' })
  const previewB = vm.viewFacs({ id: 20, original_name: 'b.png', mime_type: 'image/png' })
  imgB.resolve(new Blob(['b']))
  await previewB
  assert.equal(vm.previewVisible, true)
  assert.equal(vm.previewName, 'b.png')
  assert.equal(vm.previewUrl, 'blob:img-1')

  imgA.resolve(new Blob(['a']))
  await previewA
  assert.equal(vm.previewName, 'b.png')
  assert.equal(createdUrls, 1)

  // 关闭预览弹窗后，迟到的新预览请求不能把已关闭的预览框重新打开，且旧 URL 已释放。
  const imgC = Promise.withResolvers()
  const { options: options2 } = loadOptions('DetectionProductDrawer.vue', {
    downloadDetectionFacs: () => imgC.promise,
    URL: {
      createObjectURL: () => {
        createdUrls += 1
        return `blob:late-${createdUrls}`
      },
      revokeObjectURL: (url) => revokedUrls.push(url),
    },
  })
  const vm2 = { ...options2.data(), ...options2.methods, modelValue: true, embedded: false, row: sampleRow({ id: 1 }), previewUrl: 'blob:prev', previewVisible: true }
  const latePreview = vm2.viewFacs({ id: 30, original_name: 'c.png', mime_type: 'image/png' })
  vm2.onPreviewVisible(false)
  assert.equal(vm2.previewVisible, false)
  assert.ok(revokedUrls.includes('blob:prev'))
  imgC.resolve(new Blob(['c']))
  await latePreview
  assert.equal(vm2.previewVisible, false)
  assert.equal(vm2.previewUrl, '')
  assert.equal(createdUrls, 1)
})

test('FACS 预览后下载原文件会重新请求密文，不保存预览 Blob', async () => {
  const calls = []
  const saved = []
  const preview = new Blob(['preview'])
  const sealed = new Blob(['sealed'])
  const { options } = loadOptions('DetectionProductDrawer.vue', {
    downloadDetectionFacs: async (id, inline = false) => {
      calls.push([id, inline])
      return inline ? preview : sealed
    },
    downloadBlob: (blob, name) => saved.push([blob, name]),
    URL: { createObjectURL: () => 'blob:preview', revokeObjectURL() {} },
  })
  const vm = { ...options.data(), ...options.methods, active: true, modelValue: true, row: sampleRow() }
  await vm.viewFacs({ id: 1, original_name: 'image.png' })
  await vm.downloadPreview()
  assert.deepEqual(calls, [[1, true], [1, false]])
  assert.equal(saved[0][0], sealed)
  assert.equal(saved[0][1], 'image.png')
})

test('测序文件在切页或重置时关闭压缩包预览，迟到的上传和下载响应不串单', async () => {
  const uploadReq = Promise.withResolvers()
  const downloadReq = Promise.withResolvers()
  const emitted = []
  const downloaded = []
  const { options } = loadOptions('DetectionOrderFiles.vue', {
    uploadDetectionFile: () => uploadReq.promise,
    downloadDetectionFile: () => downloadReq.promise,
    downloadBlob: (_blob, name) => downloaded.push(name),
  })
  const row = sampleRow({
    id: 1,
    files: [{ id: 101, file_kind: 'zip', original_name: 'seq.zip', storage_path: 'seq.zip' }],
  })
  const vm = {
    ...options.data(),
    ...options.methods,
    row,
    canEdit: true,
    $emit: (event, payload) => emitted.push([event, payload]),
  }
  vm.previewId = 101
  const uploading = vm.uploadArchive({ file: { name: 'a.zip' } })
  const downloading = vm.downloadFile({ id: 101, original_name: 'seq.zip' })
  assert.equal(vm.busy, true)

  // 保活切走（deactivated）收起压缩包预览弹窗，清掉状态，迟到回包不触发写入或下载。
  options.deactivated.call(vm)
  assert.equal(vm.previewId, null)
  assert.equal(vm.busy, false)

  uploadReq.resolve({ id: 1, files: [] })
  downloadReq.resolve(new Blob(['zip']))
  await Promise.all([uploading, downloading])
  assert.deepEqual(emitted, [])
  assert.deepEqual(downloaded, [])
})

test('测序文件上传把显示状态一并交回列表', async () => {
  const emitted = []
  const { options } = loadOptions('DetectionOrderFiles.vue', {
    uploadDetectionFile: async () => ({
      id: 1,
      files: [{ id: 9, original_name: 'a.ab1', storage_path: 'a.ab1' }],
      display_status: '可合成',
    }),
  })
  const vm = {
    ...options.data(),
    ...options.methods,
    active: true,
    canEdit: true,
    row: sampleRow({ id: 1, files: [], display_status: '送测中' }),
    $emit: (event, payload) => emitted.push([event, payload]),
  }
  await vm.uploadArchive({ file: { name: 'a.ab1' } })
  assert.equal(emitted.length, 1, JSON.stringify(emitted))
  assert.equal(emitted[0][0], 'files-change')
  assert.equal(emitted[0][1].id, 1)
  assert.equal(emitted[0][1].display_status, '可合成', JSON.stringify(emitted[0][1]))
  assert.equal(emitted[0][1].files[0].original_name, 'a.ab1')
})
