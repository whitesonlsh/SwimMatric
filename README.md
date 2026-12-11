# SwimMatric — 开源游泳比赛编排管理系统

SwimMatric 是一款面向高校运动会、中小学水运会、企事业单位及游泳俱乐部打造的现代开源游泳赛事编排管理系统，覆盖 **“收表审核 → 分组排道 → 秩序册/检录/记录表 → 现场手敲成绩 → 上墙 A4 公告单 → 团体总分/成绩册/批量奖状”** 全流程。

系统采用 **Python FastAPI + SQLite + React/TypeScript** 架构，原生跨平台支持 **Windows / macOS / Linux**，无需旧版 Office/WPS 宏，支持局域网多机协同与浏览器 A4 直接打印/导出 PDF。

---

## 界面预览

| 分组排道与悬浮拖拽调道 | 键盘流极速成绩录入与实时排名 |
| :---: | :---: |
| ![分组排道](docs/screenshots/seeding.png) | ![成绩录入](docs/screenshots/results.png) |

| 团体总分与奖牌榜 | A4 秩序册与打印预览 |
| :---: | :---: |
| ![团体总分](docs/screenshots/standings.png) | ![打印预览](docs/screenshots/print_preview.png) |

---

## 核心特性

- **多赛事与灵活规则**：支持 25m / 50m 泳池、3–10 条泳道、多场次自动命名、自定义组别（支持“测试/不计分组别”）、1–20 名分值表、可选减一录取、接力加倍计分、组委会/裁判名单与专属封面上传。
- **Excel 报名表批量导入与清洗**：纯 Python 原生读取 `.xls` 与 `.xlsx`（兼容常见电子报名表模板），支持点击选择文件夹递归扫描或多文件上传；自动清洗空格/项目别名、跨 Sheet 去重、超报与不足人数审核、超 4 人接力自动拆队及兼项冲突预警。
- **智能排道与可视化拖拽调道**：遵循泳联中心向外排道规则与同单位分散避让；支持测试组自动排在项目最后一组紧邻高编号边道（如 7、8 道）；支持鼠标按住卡片悬浮拖拽换道（跨组生效）、小项目并组同游（独立排名）与防误排锁定。
- **现场键盘流极速录成绩**：支持纯数字简输（`2537` → `25.37`、`10757` → `1:07.57`）、`↑↓←→` / `Enter` 无鼠标切格、`Ctrl+S` 保存、单成绩与三表取中位切换、精简状态标记（`DNS` / `DSQ` / `其他` 备注），实时重算组名次、总名次（含并列平均分）、团体总分（同分比第一名数）与奖牌榜。
- **纯黑白激光打印友好导出（奖状保留彩色）**：
  - **赛前**：《秩序册》（A4 分页带目录页码 PDF / Word / Excel）、《检录单》（A4 PDF / Word）、《游泳成绩记录表》（A4 横向每页 2 组，支持全部或单项打印/导出）、《标准电子报名表模板》（Excel）。
  - **赛中**：A4《单项成绩公告单》（1 秒上墙直打 / Word）。
  - **赛后**：完整《比赛成绩册》（A4 PDF / Word / Excel）、《获奖与综测核对名单汇总》（Excel）、《奖状》三合一（A4 完整彩打 / 预印空白纸毫米级坐标套打 / Word 批量导出）。
- **单文件热备份与恢复**：SQLite 在线热备份 + 上传素材一键打包 `.zip`，随时迁移至新电脑或回滚。

---

## 快速开始

### 方式一：免安装绿色版（推荐，无需任何编程环境）

1. 前往本仓库 **Releases** 页面下载对应操作系统的压缩包（Windows / macOS / Linux）。
2. 解压后：
   - **Windows**：双击 `SwimMatric.exe`
   - **macOS / Linux**：终端运行 `./SwimMatric`
3. 浏览器会自动打开 `http://127.0.0.1:8000`；同一局域网内的其他电脑/手机可直接访问终端显示的局域网地址协同工作。

### 方式二：从源码运行（需 Python 3.10+ 与 Node.js 18+）

```bash
# 1. 克隆仓库
git clone https://github.com/whitesonlsh/SwimMatric.git
cd SwimMatric

# 2. 构建前端静态资源（首次运行必须执行）
cd frontend
npm install
npm run build
cd ..

# 3. 安装 Python 依赖
pip install -r requirements.txt

# 4. 启动服务（Windows 也可直接双击 start.bat，macOS/Linux 可运行 ./start.sh）
python run.py
```

### 方式三：自行打包绿色免安装版

安装 `pyinstaller` 后，一键完成前端构建与绿色版打包（输出至 `release/` 目录）：

```bash
pip install pyinstaller
python scripts/build_portable.py
```

---

## 开发与测试

```bash
# 前端开发热更新 (http://localhost:5173，API 代理至 8000)
cd frontend && npm run dev

# 后端全链路自动化测试（使用独立临时数据库与模拟数据）
python -m pytest -v
```

---

## 详细使用说明

完整的办赛六步操作指南、简输格式对照、快捷键速查与奖状套打校准教程请参阅：[使用说明.md](使用说明.md)。

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
