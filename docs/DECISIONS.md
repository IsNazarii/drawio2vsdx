# Журнал рішень

Формат: **ID — рішення.** Чому. Статус перевірки.

## Етап 0

**D-001 — Тимчасовий шаблон пакета взято з колишнього експортера draw.io.**
Бриф (§4, §8) вимагає `template/blank.vsdx`, збережений самим Visio. Поки його немає, `drawio2vsdx/template/blank.vsdx` зібрано скриптом `scripts/build_provisional_template.py` зі скелета, вбудованого у `VsdxExport.js` (jgraph/drawio v24.7.17, Apache-2.0): `[Content_Types].xml`, rels, `docProps/*`, `visio/document.xml` (зі стилями і шрифтами), майстер «Dynamic connector», `windows.xml`. Додано одну порожню сторінку, щоб письменник завжди мав базовий `PageSheet`. Цим скелетом draw.io роками генерував файли, які Visio відкривав.
*Статус:* **замінено (D-025)**. ~~Замінити на `blank.vsdx` від автора~~, щойно він з'явиться (письменник уже вміє працювати з будь-яким шаблоном: опція `--template`, базовий `PageSheet` береться з першої сторінки шаблону, сторінки/медіа/overrides перегенеровуються).

**D-002 — Масштаб 101.6 px/дюйм.**
`mxVsdxUtils.screenCoordinatesPerCm = 40`, `CENTIMETERS_PER_INCHES = 2.54` (імпортер draw.io) і `VsdxExport.prototype.CONVERSION_FACTOR = 40 * 2.54` (експортер). Отже перевірка «туди й назад» через імпорт draw.io дає ті самі розміри. Опція `--scale`.
*Статус:* підтверджено в коді.

**D-003 — Розмір сторінки Visio = bbox вмісту + 20 px поля; для порожньої сторінки — `pageWidth/pageHeight` моделі.**
Опція `--page-size` вмикає розмір сторінки draw.io (розширений до вмісту, якщо той виходить за межі). Відображення координат зосереджене в `writer/page.py::PageLayout` (X: `(px - origin_x)/scale`, Y: `height - (py - origin_y)/scale`).

**D-004 — Унікальні назви сторінок.**
Visio вимагає унікальних (без урахування регістру) непорожніх назв сторінок, draw.io — ні. Дублікати отримують суфікс ` (2)`, порожні назви — `Page-N`. Валідатор перевіряє це.

**D-005 — `docProps/app.xml`: `HeadingPairs`/`TitlesOfParts` видаляються.**
Visio записує туди список сторінок; застарілий список (від шаблону) гірший, ніж відсутній (елементи необов'язкові). *Оновлено D-025:* тепер список перегенеровується у форматі Visio.

**D-006 — Нічого не губиться мовчки навіть на етапі 0.**
Поки фігури не пишуться, кожна непорожня сторінка дає запис `unsupported/not-implemented` у звіті; `--strict` перетворює це на помилку, `--strict-warnings` — на код виходу 2.

**D-007 — Тестова інфраструктура без scikit-image.**
SSIM реалізовано на numpy (вікна 8×8, константи Wang 2004, кадрування до вмісту) у `tests/imgcompare.py`. Менше важких залежностей у `[dev]`.

**D-008 — Пошук рендерерів для тестів:** змінна оточення (`DRAWIO_PATH`, `DRAWIO_ORACLE_PATH`, `SOFFICE_PATH`) → `PATH` → `~/tools/...` (куди ставить `scripts/setup-dev-tools.sh`). Без інструментів render-тести пропускаються, а не падають. На Linux без `DISPLAY` draw.io запускається через `xvfb-run -a`.

**D-009 — Вихідники колишнього експортера.**
У тезі v26.0.16 `VsdxExport.js`/`mxVsdxCanvas2D.js` окремо вже немає (лише у мініфікованому бандлі). Останній тег з вихідниками — **v24.7.17** (`src/main/webapp/js/diagramly/vsdx/`). Там же `importer.js` (JS-порт Java-імпортера).

**D-010 — Оракул працює.** CLI draw.io Desktop v26.0.16 підтримує `-x -f vsdx` (з `--all-pages`); `scripts/make_oracle.py` експортує всі фікстури. *Статус:* перевірено локально.

**D-011 — Перевірка «туди й назад» — через експорт у XML, не PNG.** draw.io відмовляється експортувати порожню діаграму в PNG («Export failed»), навіть власний `.drawio`. Тому `test_drawio_roundtrip_imports` експортує імпортований `.vsdx` у `.drawio` і звіряє кількість і назви сторінок; PNG-порівняння (SSIM) — лише для непорожніх фікстур.

**D-012 — LibreOffice: код виходу 81** при першому запуску з новим профілем означає «перезапустіть»; тест-хелпер повторює команду один раз.

## Етап 1

**D-013 — Шаблон від автора ще не отримано.** Наданий `Новий Microsoft Visio Drawing.vsdx` мав 0 байт: це «Створити → Visio Drawing» у Провіднику, а не файл, збережений Visio. Справжній шаблон отримано згодом (D-025). Автор має десктопний Visio (ліцензійний), веб-версії поки немає; ручна перевірка й еталони — у десктопному Visio.

**D-014 — IR зберігає *ефективний* стиль.** `Cell.style` = `defaultVertex`/`defaultEdge` → іменовані стилі (по порядку, з `extend`) → явні ключі; `Cell.raw_style` — лише те, що в файлі. Значення — з `default.xml` і `mxConstants` (v24.7.17). Кольори нормалізуються в `#RRGGBB`; `default` → світла тема (білий фон, чорні лінія й текст); `light-dark(a,b)` → `a`; `none`/`transparent`/альфа 0 → «немає».

**D-015 — Підписи → `TextParagraph`/`TextRun` у читачі** (`reader/label.py`, stdlib `html.parser`). HTML: b/i/u/s, font (color/face/size), inline CSS, br, блоки, ul/ol, sup/sub; `\n` у HTML-підписі = `<br>` (як `mxText.replaceLinefeeds`); пробіли згортаються як у браузері; `&nbsp;` лишається U+00A0. Невідомі теги — лише текст.

**D-016 — Розмір шрифту, товщина лінії, поля тексту масштабуються тим самим `--scale`, що й геометрія** (px / 101.6 → дюйми; комірки з `U="PT"`). Тобто 12 px draw.io ≈ 8,5 pt у Visio, але пропорції «текст ↔ фігура» ті самі, що в draw.io. Колишній експортер робив так само (і ще множив розмір на 0,97 — ми цього не робимо). [VERIFY у Visio: чи текст не переповнює фігури.]

**D-017 — Шрифт `Helvetica` (типовий у draw.io) пишеться як `Arial`.** На Windows Helvetica немає (Windows сам підставляє Arial); у Visio краще бачити реальну назву. Інші назви — як є. Комірка `Font` — назвою шрифту, як у колишньому експортері. [VERIFY на еталоні від Visio: назва чи індекс у FaceNames.]

**D-018 — Геометрія — відносні рядки** (`RelMoveTo`/`RelLineTo`/`RelCubBezTo`), еліпс — рядок `Ellipse` з формулами `Width*…`/`Height*…`. Фігура коректно масштабується у Visio. Дуги й квадратичні криві draw.io переводяться в кубічні Без'є (`mapping/geometry.py`). Кожен підшлях — окрема секція `Geometry` з `NoFill`/`NoLine` (напр. внутрішні лінії `process`, кришка циліндра).

**D-019 — Заокруглення — комірка `Rounding`.** Прямокутник: `min(w,h)·arcSize/100` (типово 15 %), або `arcSize/2` при `absoluteArcSize`; багатокутники (`rhombus`, `hexagon`…): `arcSize/2` (типово 10 px) — як `mxShape.addPoints`. LibreOffice `Rounding` не малює (draw.io-імпорт і Visio — малюють), тому SSIM для LibreOffice трохи нижчий.

**D-020 — `direction` — у геометрії, обертання/віддзеркалення — у XForm.** `direction=north|south|west` повертає контур усередині рамки (як draw.io: малює в переставленій рамці й обертає полотно), бо в draw.io рамка не обертається. `rotation` → `Angle = -rotation` (радіани, нормалізовано до (-180°, 180°]); `flipH/flipV` → `FlipX/FlipY`. Поля підпису фігур (`boundedLbl`, `process`) повертаються/віддзеркалюються як у `mxUtils.getDirectedBounds`.

**D-021 — Текстовий блок.** Підпис усередині: блок = фігура (формули `Width*…`), поля = `spacing` + `spacingLeft/Top/…` + поля самої фігури. `labelPosition`/`verticalLabelPosition` → сусідній блок того ж розміру. `horizontal=0` → `TxtAngle = 90°`. Без `whiteSpace=wrap` draw.io не переносить рядки, а Visio переносить завжди, тому блок розширюється до оціночної ширини тексту (0,55 em на символ) з прив'язкою за `align`. Visio віддзеркалює текстовий блок разом із `FlipX/FlipY`, а draw.io — ні: позиція блоку для віддзеркалених фігур дзеркалиться наперед. *Статус:* перевірено на LibreOffice (він відтворює семантику Visio), [VERIFY у Visio].

**D-022 — Межі етапу 1 і звіт.** Лінії → `unsupported/not-implemented` (етап 2). Групи без власного вигляду пропускаються, а діти пишуться як окремі фігури в абсолютних координатах → `approx/group-flattened`; контейнери пишуться як фігура + окремі діти → `approx/container-flattened` (етап 3). Фігури без нативної геометрії (стенсили `mxgraph.*`, `image`) → пунктирна сіра заглушка з тим самим розміром і підписом → `unsupported/shape-placeholder` (етап 4: картинка). Приховані клітинки / шари → `info/hidden`.

**D-023 — Валідатор суворіший за Visio.** Додано перевірки фігур: порядок `Cell* → Trigger* → Section* → Text → … → Shapes`, у секції `Cell` перед `Row`, унікальні `Row IX` і секції, кожен `<cp>`/`<pp>` має рядок Character/Paragraph. Експорт самого draw.io (оракул) ці правила порушує, і Visio його відкривав — тож це запас міцності, а не вимога Visio.

**D-024 — SSIM-пороги окремо для LibreOffice і для «туди й назад» через draw.io.** Імпортер draw.io ігнорує зсув текстового блоку (підписи ззовні, віддзеркалення) і переносить рядки без урахування `TxtWidth`, тож для фікстур з такими підписами поріг «туди й назад» нижчий. Пороги = виміряне значення мінус запас.

**D-025 — Шаблон — порожній файл, збережений десктопним Visio 16 автора** (метричний, A4, мова uk-UA). Ставиться скриптом `scripts/install_template.py`, який очищає `docProps/core.xml` (автор, дати, назва) і прибирає мініатюру: шаблон потрапляє в кожен вихідний файл і в публічний репозиторій. У шаблоні **немає майстрів** (зокрема «Dynamic connector») і теми — етап 2 будує лінії без майстра. `docProps/app.xml`: `HeadingPairs`/`TitlesOfParts` перегенеровуються з назвами наших сторінок (локалізований заголовок «Сторінки» береться з шаблону). `PageScale`/`DrawingScale` беруться з шаблону (1:1, одиниці MM), щоб лінійки Visio були в мм.

**D-026 — `DrawingSizeType = 3` (власний розмір).** Visio-шаблон має `0` («як у принтера»), за якого Visio може змінити розмір сторінки під папір. [VERIFY у Visio.]

**D-027 — Текст: рядок Character `IX=0` = формат першого символу, а `<cp>` іде перед `<pp>`.** LibreOffice застосовує рядок 0 до початку тексту незалежно від першого `<cp>` (знайдено на реальній топології: `<font style="font-size: 36px">1</font>` виходив 14 px). Visio пише так само.

**D-022a — Ручна перевірка етапів 0–1 у десктопному Visio пройдена** (автор, 2026-12-12: «на перший погляд все ок»): `stage0-empty`, `stage0-3pages-cyrillic`, `stage1-all`. Деталі [VERIFY] нижче лишаються відкритими до еталонів.

## Етап 2

**D-028 — Маршрут лінії — порт маршрутизації mxGraph, а не власний алгоритм** (`mapping/route.py`). draw.io не зберігає фактичну ламану, тому перенесено `mxGraphView.updateEdgeState` (фіксовані точки `exit/entry` з `dx/dy`, `exitPerimeter`, плаваючі кінці через периметр, `getNextPoint`), `mxEdgeStyle` (`OrthConnector` з таблицями `routePatterns`, `SegmentConnector`, `ElbowConnector`/`SideToSide`/`TopToBottom`, `EntityRelation`, `Loop`) і периметри rectangle/ellipse/rhombus/triangle; решта периметрів (hexagon, parallelogram, …) — рамкою з приміткою у звіті. Округлення як у JS (`Math.round`). **[VERIFY брифу закрито]:** SVG-експорт draw.io містить `data-cell-id` у кожної лінії, тож шляхи зіставляються за id. *Статус:* збіг до пікселя (кінці під стрілкою — на тій самій прямій) для 77 ліній: усі 27 у `ring-censored` і всі у `edges-routes`/`edges-style`; тест `test_routes_match_drawio_svg` (з draw.io) + знімок маршрутів `test_routes_match_snapshot` (без draw.io).

**D-029 — Лінія = автономний «Dynamic connector» без майстра.** У шаблоні немає майстрів (D-025), тому всі комірки майстра Visio пишуться явно, як у збереженому Visio файлі: локальний початок — точка Begin (`Width=GUARD(EndX-BeginX)`, `Height=GUARD(EndY-BeginY)` — можуть бути від'ємні, `LocPin=Width*0.5…`, `PinX=GUARD((BeginX+EndX)/2)`), `BeginX/EndX` з `_WALKGLUE(...)`, `BegTrigger/EndTrigger` з `_XFTRIGGER(Sheet.N!EventXFMod)`, `ObjType=2`, `GlueType=2`, `LockHeight`, `NoAlignBox`, `DynFeedback=2`, `NoLiveDynamics`, `ShapeSplittable`. `Geometry` — `MoveTo`/`LineTo` в абсолютних локальних дюймах (як у майстрі), `NoFill=1`.

**D-030 — Приклеювання.** Плаваючий кінець → динамічне приклеювання до фігури (`Connect ToCell=PinX ToPart=3`, `FromPart` 9/12). Кінець з `exitX/exitY`/`entryX/entryY` → рядок у розділі `Connection` цільової фігури (формули `Width*fx`/`Height*fy`, з урахуванням обертання й віддзеркалення фігури; однакові точки не дублюються) і приклеювання до нього: `ToCell=Connections.Xk`, `ToPart=100+k-1`, `BeginX = PAR(PNT(Sheet.N!Connections.Xk,Sheet.N!Connections.Yk))` [VERIFY на `ref-connectors`]. Кінець, прикріплений до клітинки, якої у Visio немає (невидима група), не клеїться → `approx/edge-unglued`. Лінія до прихованої фігури не малюється (як у draw.io) → `info/hidden`.

**D-031 — `--reroute never|asneeded|freely` → `ConFixedCode` 2|1|0** (документація Microsoft: 0 — вільно, 1 — за потреби, 2 — ніколи; 4–6 — внутрішні, Visio сам пише 6). Типово `never`: маршрут draw.io не змінюється. `ShapeRouteStyle` = 1 (прямокутний) для ортогональних стилів, 2 (прямий) для ліній без `edgeStyle`; `ConLineRouteExt` = 1, для `curved=1` — 2. [VERIFY у Visio: при відкритті маршрут не змінюється, при перетягуванні фігури лінія йде за нею.]

**D-032 — Стрілки.** Номери Visio — таблиця `ARROWS_MAP` колишнього експортера draw.io (узгоджена з таблицею його VSDX-імпортера: 4/14 block, 5/17 classic, 10/20 oval, 11/22 diamond, 24–30 ER…, ненаповнені — окремі номери). Маркери без відповідника (openThin, async, box, halfCircle, doubleBlock, cross, …) → найближча стрілка + `approx/edge-style`. Розмір: px → 0…6 за порогами 2/4/6/8/12/22, щоб типовий розмір draw.io 6 px = «середній» Visio (експортер draw.io тут непослідовний). [VERIFY номери й розміри на `ref-connectors`.] LibreOffice малює стрілки помітно більшими, ніж draw.io, тому SSIM для `edges-style` нижчий.

**D-033 — Підписи ліній.** Позиція — `mxGraphView.getPoint` (x ∈ [-1,1] уздовж маршруту, y — перпендикулярний зсув, `offset`). Основний підпис (значення лінії, а якщо його немає — перший дочірній підпис) — текст самого з'єднувача: `TxtPinX/Y = SETATREF(Controls.TextPosition…)` з рядком `Control` «TextPosition», як у майстрі (у Visio підпис можна тягати маркером). Додаткові дочірні підписи → окремі текстові фігури → `approx/edge-label`; щоб вони йшли за лінією (як у draw.io), `PinX/PinY` — формули від з'єднувача: сталий зсув від `BeginX/Y` (підпис у першій третині, x < -1/3), від `EndX/Y` (x > 1/3) або від середини між ними, напр. `Sheet.5!BeginX+0.1 in` (знайдено при ручній перевірці: без формул підписи `src`/`dst` лишалися на місці). Якщо підпис перетягнути у Visio, формула замінюється значенням — далі він стоїть, де поставили. [VERIFY у Visio.] Фон підпису (`labelBackgroundColor`, у ліній типово білий) → `TextBkgnd`.

**D-034 — Інше в лініях.** `rounded=1` (типово для ліній draw.io) → `Rounding = arcSize/2` (типово 10 px; LibreOffice не малює). `curved=1` → крива draw.io (квадратичні сегменти через середини) апроксимується ламаною → `approx`. `jumpStyle` → `ConLineJumpCode=2` + `ConLineJumpStyle` (arc 1, gap 2, sharp 3) — стрибки малює сам Visio → `info/line-jumps`; без `jumpStyle` → `ConLineJumpCode=1` (ніколи). `flowAnimation` → пунктир (`LinePattern` 2), як draw.io малює її статично; анімації у Visio немає → `approx` (знайдено при ручній перевірці: була суцільна лінія). Межі сторінки враховують маршрути й підписи ліній. Ширина текстового блоку без переносу — оцінка ×1,1 + 2 px (великі літери не вміщалися).

**D-035 — `swimlane` — нативна фігура вже зараз** (знайдено при ручній перевірці: контейнер виходив сірою заглушкою). Як `mxSwimlane.paintSwimlane`: шапка висотою `startSize` (стиль `swimlane` — 23 px, інакше 40) з заливкою й обведенням, тіло — лише обведення (`swimlaneFillColor` → тіло заливається кольором фігури: у Visio один колір заливки на фігуру); `horizontal=0` → шапка ліворуч. Підпис — у шапці (`getLabelBounds`). Для поверненого тексту (`horizontal=0`) поля фігури зменшують сам текстовий блок, а не стають полями тексту: Visio застосовує поля в системі координат поверненого блоку. Справжній контейнер Visio (діти всередині, рух разом) — етап 3; поки `approx/container-flattened`.

## Відкриті [VERIFY]
- Усе з брифу, що потребує еталонів Visio (§8).
- D-016 (розмір тексту), D-017 (`Font` назвою), D-021 (віддзеркалення текстового блоку), шаблони штрихування (`LinePattern` 2/3) і градієнт (`FillPattern` 25–30) — на `ref-basic.vsdx`.
- D-030 (приклеювання до точки з'єднання), D-031 (поведінка перемаршрутизації), D-032 (номери й розміри стрілок), `ConLineJumpStyle` — на `ref-connectors.vsdx` і вручну у Visio.
