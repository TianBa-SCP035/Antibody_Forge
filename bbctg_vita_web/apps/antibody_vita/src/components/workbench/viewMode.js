// Vite 解析不带后缀的路径时先找到这个文件。实现在 viewMode.ts，避免两份逻辑。
export {
  WORKBENCH_VIEW,
  EXCEL_VIEW,
  clearWorkbenchViewModes,
  coerceWorkbenchViewMode,
  readWorkbenchViewMode,
  writeWorkbenchViewMode,
} from './viewMode.ts'
