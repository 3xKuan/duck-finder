# duck-finder

[English](README.md) | 繁體中文

問鴨子「剪刀在哪？」，牠會想起剪刀放在哪裡，然後走過去給你看。

![鴨子走向剪刀的模擬畫面（2 倍速）](docs/demo.gif)

這個專案在模擬器裡操作 [Microduck](https://github.com/pollen-robotics/microduck) 雙足機器人。**只在模擬器測過，還沒有在真的鴨子上測過。** 非官方專案，與 Pollen Robotics 無關。

## 安裝

需要 Git 和 Python 3.12，不需要顯卡。

```bash
python3.12 -m venv .venv
source .venv/bin/activate        # Windows：.venv\Scripts\activate
pip install -r requirements.txt
python download_assets.py        # 下載鴨子模型和官方走路模型
```

## 使用

```bash
python ask.py                    # macOS 請用 mjpython ask.py
```

輸入「剪刀在哪？」或「我的皮夾咧」，鴨子就會在視窗裡走過去。中文和英文都聽得懂，但畫面上的回答是英文。

- 想改物品或位置，編輯 `data/room.json`。
- 想教牠新的說法，編輯 `data/vocabulary.json`。

## 測試結果

過關標準在正式測試前就寫在 [`evaluation/criteria.json`](evaluation/criteria.json)。每一趟的物品位置、起點和方向都是隨機的，和開發時用的不同。

| 項目 | 標準 | 結果 |
|---|---|---|
| 聽懂問題 | 至少對 95% | 94 題全對（英文 50 題、中文 44 題） |
| 停在物品 30 公分內 | 100 趟至少 80 趟 | 100 趟 |
| 跌倒 | 少於 5 次 | 0 次 |

每趟時間的中位數是 16 秒，最久 42 秒。逐趟紀錄在 [`evaluation/results/trips.csv`](evaluation/results/trips.csv)。

```bash
python -m evaluation.run         # 重跑正式測試，4 核心電腦約 20 秒
python -m pytest                 # 檢查程式邏輯，不需要下載模型
```

### 這個成績不代表什麼

- 鴨子直接知道自己和物品的**準確位置**。真機的定位有誤差，也常常報不出位置。
- 房間裡只有牆壁和 5 個小方塊，**沒有家具**，地板完全平坦。
- 問題和辨識規則是同一個作者寫的，別人的問法可能會讓它聽不懂。
- 物品是彩色方塊，鴨子**沒有用相機看**。東西被移走，牠不會知道。

## 原理

請看 [`docs/how-it-works.md`](docs/how-it-works.md)（英文）。

## 授權

程式碼採用 Apache 2.0。另外下載的鴨子 3D 模型檔由 Pollen Robotics 製作，採用 CC BY-NC-SA 4.0，**僅限非商業用途**；上方的動畫呈現了這些模型，也適用相同授權。詳見 [`NOTICE`](NOTICE)。
