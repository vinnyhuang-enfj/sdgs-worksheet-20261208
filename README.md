# 第 13 堂學習單

依 sdgs-worksheet-20261208.docx 建立八段參訪學習單。

- 使用佛光永續學院單次 PKCE 登入，姓名與單位由伺服器驗證的學員資料帶入。
- 第 3 段依來源切換 16 種樹木複選或植物名稱輸入。
- 各段完成後送出；同學年度、同學員保留一筆可更新的答案。
- 清除重填只清除畫面；不變更簽到、請假、補課或 NSP 紀錄。
- Turso 連線與 SECRET_KEY 只使用伺服器環境變數。

UAT：https://sdgs-worksheet-20261208.vercel.app/
PRD：https://sdgs-worksheet-20261208-prd.vercel.app/

兩環境使用相同程式，PLATFORM_ORIGIN、ATTENDANCE_ORIGIN、WORKSHEET_ORIGIN 分別設定對應站台；資料庫與 SECRET_KEY 各自獨立。

本機使用隔離 SQLite：安裝 requirements.txt，設定 PYTHON_DOTENV_DISABLED=1、DATABASE_PATH 後，先執行 api.storage.execute(api.storage.SCHEMA)，再用 uvicorn api.index:app 啟動。測試使用 python -m unittest tests.test_app。雲端資料表由發布流程建立，應用程式不在每次載入時遷移資料。
