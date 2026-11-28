# 安裝與部署

## 本機執行

1. 安裝 [Node.js](https://nodejs.org/) 22 以上版本。
2. 完整解壓縮專案 ZIP。
3. Windows 可雙擊 `啟動網站.cmd`。也可在 `sendai-guide` 資料夾內執行 `npm start`。
4. 開啟 [本機仙台導覽](http://127.0.0.1:5176/)。

網站透過 HTTP 載入圖資及程式模組。直接雙擊 `index.html` 時，頁面會提供啟動本機伺服器的方法。

## GitHub Pages

1. 將專案檔案提交到 GitHub 儲存庫根目錄。
2. 在 **Settings → Pages → Build and deployment** 選擇 **GitHub Actions** 作為發佈來源。
3. 推送到 `main`，或在 **Actions** 手動執行「部署仙台全市導覽至 GitHub Pages」。流程會先執行 `npm run check`，再打包及發佈。
4. 等待部署工作完成，從 **Settings → Pages** 取得可分享的公開網址。

WebGL 可用時會顯示 3D 地圖與自由飛行。在 WebGL 不可用的瀏覽器中提供平面地圖。

## 選用圖資更新

以下指令供維護者重新建立圖資。向量轉換需 Python 3，高程轉換需暫時安裝 `sharp`。請將日期改為實際擷取日期。

```sh
node --use-system-ca scripts/fetch_sendai_map.mjs map-sources
python -B scripts/prepare_sendai_map.py --source-dir map-sources --date YYYY-MM-DD
npm install --no-save --no-package-lock sharp
node --use-system-ca scripts/fetch_sendai_terrain.mjs data/terrain.json
npm run check
```
