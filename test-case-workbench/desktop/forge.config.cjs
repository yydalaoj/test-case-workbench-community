const path = require('node:path')
const { externalSymlinks, repairRuntimeSymlinks, runtimeLayout } = require('./scripts/runtime-symlinks.cjs')

const runtimeSource = path.join(__dirname, 'runtime')

module.exports = {
  packagerConfig: {
    asar: true,
    name: 'AI Test Case Workbench',
    executableName: 'ai-test-case-workbench',
    appBundleId: 'com.yydalaoj.testcaseworkbench.community',
    appCategoryType: 'public.app-category.developer-tools',
    extraResource: [
      runtimeSource,
      path.resolve(__dirname, '../../LICENSE'),
      path.resolve(__dirname, '../frontend/THIRD_PARTY_NOTICES.md'),
    ],
    ignore: [/^\/runtime(?:\/|$)/, /^\/\.pyinstaller(?:\/|$)/, /^\/out(?:\/|$)/],
  },
  // extraResource is copied after packagerConfig.afterCopy, so links are fixed once the app is complete.
  hooks: {
    postPackage: async (_, { outputPaths, platform }) => {
      for (const appOutDir of outputPaths) {
        const runtime = runtimeLayout(appOutDir, platform)
        repairRuntimeSymlinks(runtime, runtimeSource)
        const external = externalSymlinks(runtime)
        if (external.length) throw new Error(`Packaged runtime links outside the app: ${external.join(', ')}`)
      }
    },
  },
  makers: [
    {
      name: '@electron-forge/maker-zip',
      platforms: ['darwin', 'win32'],
    },
    {
      name: '@electron-forge/maker-deb',
      config: { options: {
        name: 'ai-test-case-workbench',
        productName: 'AI Test Case Workbench',
        bin: 'ai-test-case-workbench',
        maintainer: 'test-case-workbench contributors',
        homepage: 'https://github.com/yydalaoj/test-case-workbench-community',
        categories: ['Development'],
      } },
    },
  ],
}
