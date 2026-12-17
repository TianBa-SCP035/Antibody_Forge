import assert from 'node:assert/strict'
import test from 'node:test'

import { isOfficeName, officeDrop, rawFoldersFromTransfer } from './affinityStageDrop.js'

function fileEntry(name, size = 4) {
  return {
    isFile: true,
    isDirectory: false,
    name,
    file(resolve) {
      resolve({ name, size })
    },
  }
}

function dirEntry(name, children) {
  const pending = [...children]
  return {
    isFile: false,
    isDirectory: true,
    name,
    createReader() {
      return {
        readEntries(resolve) {
          resolve(pending.splice(0, 1))
        },
      }
    },
  }
}

function transfer(entries, files = []) {
  return {
    items: entries.map((entry) => ({
      kind: 'file',
      webkitGetAsEntry: () => entry,
    })),
    files,
  }
}

test('报告只收 xls 和 xlsx，文件夹里的表格也收', async () => {
  assert.equal(isOfficeName('报告.XLSX'), true)
  assert.equal(isOfficeName('报告.xls'), true)
  assert.equal(isOfficeName('报告.pdf'), false)
  assert.equal(isOfficeName('报告.xlsx.txt'), false)
  const nested = dirEntry('一批', [
    fileEntry('曲线.xlsx', 8),
    fileEntry('说明.pdf', 3),
    fileEntry('空表.xls', 0),
  ])
  const dropped = await officeDrop(transfer([
    fileEntry('直接.xlsx', 2),
    nested,
    fileEntry('笔记.txt', 1),
  ]))
  assert.deepEqual(dropped.accepted.map((file) => file.name), ['直接.xlsx', '曲线.xlsx'])
  assert.equal(dropped.rejected, 2)
})

test('原始数据按顶层文件夹分批，散文件不收', async () => {
  const first = dirEntry('第一夹', [fileEntry('a.csv', 1), dirEntry('子目录', [fileEntry('b.csv', 2)])])
  const second = dirEntry('第二夹', [fileEntry('c.csv', 3)])
  const mixed = await rawFoldersFromTransfer(transfer([
    first,
    fileEntry('loose.txt', 1),
    second,
  ]))
  assert.equal(mixed.loose, true)
  assert.deepEqual(mixed.folders.map((folder) => folder.name), ['第一夹', '第二夹'])
  assert.deepEqual(mixed.folders[0].files.map((file) => file.name), ['a.csv', 'b.csv'])
  assert.deepEqual(mixed.folders[1].files.map((file) => file.name), ['c.csv'])
  const onlyFiles = await rawFoldersFromTransfer(transfer([fileEntry('loose.txt', 1)]))
  assert.deepEqual(onlyFiles.folders, [])
  assert.equal(onlyFiles.loose, true)
  const noEntries = await rawFoldersFromTransfer({ items: [], files: [{ name: 'loose.txt', size: 1 }] })
  assert.equal(noEntries.loose, true)
  assert.deepEqual(noEntries.folders, [])
})
