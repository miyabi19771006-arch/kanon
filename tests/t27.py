# -*- coding: utf-8 -*-
# 出荷を使わない（既定）
#  ・新しい端末も、いま使っている端末も、出荷はオフで始まる。出荷の記録は消えない
#  ・販売は店・品目・売れた数・単価をそのまま入れる。棚の在庫は見ない
#  ・メールとスプレッドシートの取り込みも、棚の在庫を見ずに入れる
#  ・集計・ヘッダー・朝の要約・一覧・カレンダーから、出荷・棚残・販売率が消える
#  ・設定でオンにすると、元どおり出荷と棚の在庫に戻る
import asyncio, os, json, pathlib
from playwright.async_api import async_playwright
ROOT = pathlib.Path(__file__).resolve().parent.parent
APP  = os.environ.get("KANON", str(ROOT / "index.html"))
APPURL = "file://" + APP
OUTDIR = os.environ.get("KANON_OUT", str(ROOT / "tests" / "_shots"))
os.makedirs(OUTDIR, exist_ok=True)
OUT = OUTDIR

ok = []; ng = []; errs = []
def t(c, m): (ok if c else ng).append(m)

GSURL = "https://script.google.com/macros/s/AKfycbTEST_kanon_0123456789abcdefXYZ/exec"
SHEET = {"app": "kanon-sheet", "ver": 1, "at": "2026-12-02T12:00:00+09:00",
  "sales": [{"row": 2, "date": "2026-11-23", "store": "道の駅おおさと", "seller": "佐藤 ふみ子", "item": "チンゲン菜",
             "kind": "農産物", "qty": 4, "price": 130, "amt": 520, "at": "18:46"}],
  "exp": []}

async def vis(pg, sel):
    return await pg.evaluate(f"(()=>{{const e=document.querySelector({sel!r});return !!(e&&e.getClientRects().length)}})()")

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2, color_scheme='dark')
        pg = await ctx.new_page()
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.on('console', lambda m: errs.append('CON ' + m.text) if m.type == 'error' else None)
        async def gsroute(route):
            await route.fulfill(status=200, headers={"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"},
                                body=json.dumps(SHEET, ensure_ascii=False))
        await pg.route("https://script.google.com/**", gsroute)

        # ---- 1. 新しい端末は出荷オフ ----
        await pg.goto(APPURL); await pg.wait_for_timeout(800)
        t(await pg.evaluate("D.shipOn") == False, '新しい端末は出荷オフ')
        await pg.evaluate("goto('p-rec')"); await pg.wait_for_timeout(250)
        t(not await vis(pg, '#m-ship'), '記録に「出荷」が出ない')
        t(await pg.evaluate("$('m-rec').getAttribute('aria-pressed')") == 'true', '販売で開く')
        hd = await pg.inner_text('.hd-figs')
        t('今日の売上' in hd and '年の売上' in hd and '棚' not in hd and '出荷' not in hd, 'ヘッダーは売上だけ ' + hd.replace('\n', ' '))
        await pg.evaluate("goto('p-set')"); await pg.wait_for_timeout(250)
        t(await pg.inner_text('#shipTog') == 'オフ', '設定もオフ')
        t(not await vis(pg, '#expShip'), '出荷CSVのボタンは出ない')
        t(not await vis(pg, '#auditBox'), '「記録の点検」（出荷と販売のつじつま）は出ない')

        # ---- 2. 販売を直接入れる ----
        await pg.evaluate("goto('p-rec')"); await pg.evaluate("mode('m-rec')"); await pg.wait_for_timeout(250)
        await pg.evaluate("$('rcDate').value='2026-11-23';renderRecover()"); await pg.wait_for_timeout(150)
        t(await pg.evaluate("document.querySelectorAll('#rcBody .sh-card').length") == 0, '棚のカードは出ない')
        await pg.click('#rcStore .chip:has-text("元気くん市場仙台南店")'); await pg.wait_for_timeout(150)
        await pg.click('#rsSave'); await pg.wait_for_timeout(200)
        t(await pg.evaluate("$('fldRsCrop').classList.contains('bad')"), '品目を選ばずに押すと赤くなる')
        t(await pg.evaluate("D.moves.length") == 0, '足りないときは入らない')
        await pg.click('#rsCrop .chip:text-is("トウモロコシ")')
        await pg.fill('#rsQty', '16'); await pg.fill('#rsPrice', '420'); await pg.wait_for_timeout(100)
        tot = await pg.inner_text('#rsTot')
        t('16点 × 420円 ＝ 6,720円' in tot and '手数料' in tot, '合計と手数料の目安が出る ' + tot)
        await pg.click('#rsSave'); await pg.wait_for_timeout(300)
        mv = await pg.evaluate("D.moves.map(m=>[m.date,m.type,m.store,m.crop,m.qty,m.price])")
        t(mv == [['2026-11-23', 'sold', '元気くん市場仙台南店', 'トウモロコシ', 16, 420]], '棚なしで売上が入る ' + str(mv))
        t('6,720円' in await pg.inner_text('#rsDay'), 'その日のその店の売上が出る')
        t('16' in await pg.inner_text('#rcStore .chip[aria-pressed="true"]'), '店のボタンにその日の点数が出る')
        t(await pg.input_value('#rsQty') == '1', '数は1に戻る')
        t(await pg.input_value('#rsPrice') == '420', '単価は残る')
        # 同じ店で2つ目（単価違い）
        await pg.fill('#rsQty', '1'); await pg.fill('#rsPrice', '450'); await pg.click('#rsSave'); await pg.wait_for_timeout(300)
        t(await pg.evaluate("D.moves.length") == 2, '続けて入れられる')
        # 取り消し
        await pg.evaluate("undoLast()"); await pg.wait_for_timeout(250)
        t(await pg.evaluate("D.moves.length") == 1, '取り消せる')
        # 品目を選び直すと、その店で最後の単価が入る
        await pg.click('#rsCrop .chip:text-is("小松菜")'); await pg.wait_for_timeout(100)
        await pg.fill('#rsPrice', '0')
        await pg.click('#rsCrop .chip:text-is("トウモロコシ")'); await pg.wait_for_timeout(100)
        t(await pg.input_value('#rsPrice') == '420', 'その店で最後の単価を入れておく')
        # 日付を変えると、その日の一覧は空
        await pg.click('#rcNext'); await pg.wait_for_timeout(200)
        t(await pg.inner_text('#rsDay') == '', '翌日はまだ何もない')
        t(await pg.input_value('#rsQty') == '1', '日付を変えても入れかけの数は残る')
        await pg.screenshot(path=os.path.join(OUT, 'noship_sale.png'))

        # ---- 3. 直すとき、棚のつじつまで止めない ----
        mid = await pg.evaluate("D.moves[0].id")
        await pg.evaluate(f"openEdit('moves','{mid}')"); await pg.wait_for_timeout(300)
        t(not await vis(pg, '#eType'), '直す画面に「回収」は出ない')
        await pg.fill('#eMQty', '20'); await pg.click('#eOk'); await pg.wait_for_timeout(300)
        t(await pg.evaluate("D.moves[0].qty") == 20, '出荷がなくても売れた数を直せる')

        # ---- 4. メールとスプレッドシートの取り込みは棚を見ない ----
        await pg.evaluate("D.calias={'チンゲン菜':'チンゲンサイ'};save()")
        rows = await pg.evaluate("""simpBuild({mails:[{date:'2026-11-23',at:'18:46',guessed:false,
          items:[{name:'チンゲン菜',price:130,qty:4,amt:520,store:'道の駅おおさと'}]}]}).map(r=>[r.skip,r.qty,r.why.join('/')])""")
        t(rows == [[False, 4, '']], 'メールの取り込みは在庫を見ない ' + str(rows))
        await pg.evaluate(f"localStorage.setItem('kanon:gs',JSON.stringify({{on:true,url:{GSURL!r}}}));applyFeat()")
        await pg.evaluate("mode('m-rec')"); await pg.wait_for_timeout(150)
        await pg.click('#gsOpenRec'); await pg.wait_for_timeout(900)
        s0 = await pg.evaluate("gsSales.map(r=>[r.on,r.qty,(r.why||[]).join('/')])")
        t(s0 == [[True, 4, '']], 'スプレッドシートの売上も入る ' + str(s0))
        await pg.click('#gsOk'); await pg.wait_for_timeout(400)
        t(await pg.evaluate("D.moves.filter(m=>m.crop==='チンゲンサイ').length") == 1, '取り込める')
        await pg.click('#gsOpenRec'); await pg.wait_for_timeout(900)
        t(await pg.evaluate("gsSales[0].done") == True, '二度目は取り込み済み（二重にならない）')
        await pg.click('#gsCancel'); await pg.wait_for_timeout(200)

        # ---- 5. 集計・一覧・カレンダー・朝の要約 ----
        await pg.evaluate("""()=>{D.ship.push({id:'old1',date:'2026-11-23',crop:'トウモロコシ',store:'元気くん市場仙台南店',qty:30,price:420});
          uFrom='';uTo='';save();refreshAll()}""")
        await pg.evaluate("goto('p-sum')"); await pg.wait_for_timeout(400)
        sm = await pg.inner_text('#uBody')
        t('販売率' not in sm and '棚残' not in sm and '持込' not in sm, '集計に販売率・棚残・持込が出ない')
        t('出荷' not in sm, '集計に「出荷」の字が出ない')
        t('売れた 20点' in sm, '店舗別は売れた数だけ')
        await pg.evaluate("goto('p-list')"); await pg.evaluate("setListView('list')"); await pg.wait_for_timeout(300)
        seg = await pg.evaluate("""[...document.querySelectorAll('#lSeg button')].filter(b=>b.getClientRects().length).map(b=>b.dataset.k)""")
        t('ship' not in seg, '一覧に出荷の種類が出ない ' + str(seg))
        t(await pg.evaluate("lKind") == 'moves', '一覧は販売で開く')
        await pg.evaluate("()=>{calSel='2026-11-23';calYM='2026-11';setListView('cal');renderCal();renderCalDay()}"); await pg.wait_for_timeout(300)
        cd = await pg.inner_text('#calDay')
        t('出荷' not in cd and '販売' in cd, 'カレンダーにも出荷が出ない')
        dots = await pg.evaluate("""[...document.querySelectorAll('[data-cal="2026-11-23"] .cdot')].map(d=>d.className)""")
        t(not any('t-ship' in d for d in dots), 'カレンダーの点にも出荷がない')
        await pg.evaluate("()=>{D.ship.push({id:'old2',date:today(),crop:'小松菜',store:D.stores[0],qty:5,price:100});renderAM()}")
        t('出荷' not in await pg.inner_text('#amBody'), '朝の要約に出荷予定が出ない')

        # ---- 6. オンに戻すと元どおり ----
        await pg.evaluate("goto('p-set')"); await pg.wait_for_timeout(200)
        await pg.click('#shipTog'); await pg.wait_for_timeout(300)
        t(await pg.evaluate("D.shipOn") == True and await pg.inner_text('#shipTog') == 'オン', 'オンにできる')
        await pg.evaluate("goto('p-rec')"); await pg.wait_for_timeout(200)
        t(await vis(pg, '#m-ship'), '出荷が戻る')
        await pg.evaluate("mode('m-rec')"); await pg.wait_for_timeout(250)
        t(await pg.evaluate("!document.getElementById('rsSave')"), '販売は棚の入れ方に戻る')
        t('棚に残り' in await pg.inner_text('.hd-figs'), 'ヘッダーも戻る')
        t(await pg.evaluate("D.ship.length") == 2, '出荷の記録は残っていた')
        await pg.evaluate("goto('p-sum')"); await pg.wait_for_timeout(300)
        t('持込' in await pg.inner_text('#uBody'), '集計に持込が戻る')
        await pg.evaluate("goto('p-set')"); await pg.wait_for_timeout(200)
        await pg.click('#shipTog'); await pg.wait_for_timeout(300)
        t(await pg.evaluate("D.shipOn") == False, 'またオフにできる')

        # ---- 7. いま使っている端末（出荷の記録あり）も、オフになるが記録は残る ----
        await pg.evaluate("""()=>{const d=JSON.parse(localStorage.getItem('nokiroku:v2'));
          delete d.shipOn; d.seed=6; localStorage.setItem('nokiroku:v2',JSON.stringify(d))}""")
        await pg.reload(); await pg.wait_for_timeout(800)
        t(await pg.evaluate("D.shipOn") == False and await pg.evaluate("D.seed") >= 7, '更新した端末も出荷オフ')
        t(await pg.evaluate("D.ship.length") == 2, '出荷の記録は消えない')

        t(len(errs) == 0, 'JSエラーなし ' + str(errs[:3]))
        await b.close()

try: asyncio.run(main())
except Exception as ex: ng.append('途中で止まった: ' + str(ex).split(chr(10))[0])
print('\n'.join('OK ' + x for x in ok)); print('\n'.join('NG ' + x for x in ng))
