// Runs favorites.js in a real browser on imitated favourites pages. Every request is answered here, nothing goes online.
//   npm i --no-save playwright && npx playwright install chromium-headless-shell && node --test tests/favorites.test.mjs
// PLAYWRIGHT_HOME and CHROMIUM point to an installation and a browser that already exist. BROWSER may also be firefox or webkit.
import assert from "node:assert/strict";
import {createRequire} from "node:module";
import {readFile} from "node:fs/promises";
import {availableParallelism} from "node:os";
import {after, before, describe, test} from "node:test";

const load = createRequire(process.env.PLAYWRIGHT_HOME ? process.env.PLAYWRIGHT_HOME + "/" : import.meta.url);
let playwright = null;
try { playwright = load("playwright"); } catch { /* reported by each test */ }
const skip = playwright ? false : "playwright is not installed";
const script = await readFile(new URL("../scripts/favorites.js", import.meta.url), "utf8");
const FAST = {pause: 60, settle: 60, stall: 4};
let browser;
before(async () => { if (playwright) browser = await playwright[process.env.BROWSER || "chromium"].launch({executablePath: process.env.CHROMIUM || undefined}); });
after(async () => browser?.close());

// A list that grows while it is scrolled, inside its own scroll container, next to a hidden list of another tab.
// The real page ends with a footer full of links to videos of strangers.
const footer = '<footer class="user-page-footer"><a href="https://www.douyin.com/video/7000000000000008888?source=Baiduspider">hot</a></footer>';
const douyin = `<body style="margin:0"><div style="display:none"><a href="/video/7000000000000009999">like</a></div>
<div class="route-scroll-container" style="height:600px;overflow-y:auto"><ul id="list" style="margin:0"></ul><div id="end"></div>${footer}</div><script>
  const list = document.getElementById("list"), box = list.parentElement; let made = 0, busy = false;
  const more = () => { for (let i = 0; i < 18 && made < 146; i++, made++) list.insertAdjacentHTML("beforeend",
    '<li style="display:inline-block;width:30%;height:220px"><a style="display:block;height:200px" href="' +
    (made === 32 ? "//www.douyin.com/article/" : made % 25 === 24 ? "/note/" : "//www.douyin.com/video/") + (7000000000000000000n + BigInt(made)) + '?previous_page=web">work</a></li>'); };
  more(); box.onscroll = () => { if (!busy && box.scrollTop + box.clientHeight > box.scrollHeight - 300) { busy = true;
    setTimeout(() => { more(); busy = false; if (made === 146) document.getElementById("end").textContent = "暂时没有更多了"; }, 90); } };
</script></body>`;

// Only the rows on screen exist. Another tab is pushed out sideways, and each note has a hidden link without its token.
// The tabs stand side by side in one strip. Where the one before reaches onto the screen, its frame cuts it off.
const xiaohongshu = `<body style="margin:0;overflow-x:hidden"><div>笔记・57</div><div style="position:relative">
<div style="position:absolute;left:-1300px;width:1200px"><a style="display:block;height:50px" href="/explore/${"f".repeat(24)}?xsec_token=OTHER">own</a></div>
<div style="position:absolute;left:-1240px;width:1300px;height:1px;overflow:hidden"><a style="position:absolute;left:1200px;top:300px;width:80px;height:60px"
  href="/user/profile/${"a".repeat(24)}/${"e".repeat(24)}?xsec_token=OTHER&amp;xsec_source=pc_user">own, cut off</a></div>
<div id="list" style="position:relative;height:5700px"></div></div><script>
  const list = document.getElementById("list"), id = (i) => i.toString(16).padStart(24, "0");
  const draw = () => { const top = scrollY - 400, end = scrollY + innerHeight + 400; list.innerHTML = "";
    for (let i = 0; i < 57; i++) if (i * 100 >= top && i * 100 <= end) list.insertAdjacentHTML("beforeend",
      '<section style="position:absolute;top:' + i * 100 + 'px;height:90px;width:200px"><a href="/explore/' + id(i) + '" style="display:none"></a>' +
      '<a style="display:block;height:60px" href="/user/profile/${"a".repeat(24)}/' + id(i) + '?xsec_token=T' + i + '%3D&amp;xsec_source=pc_collect&amp;share=me">note</a>' +
      '<a style="display:block;height:20px" href="/user/profile/${"b".repeat(24)}">author</a></section>'); };
  draw(); onscroll = draw;
</script></body>`;

// Rows come in pages and leave the document again. Photos and quoted posts point elsewhere. Every other row has the
// newer layout, whose time stamp is a bare link and whose quoted post carries a link of its own.
const x = `<body style="margin:0"><main id="list" style="position:relative"></main><script>
  const list = document.getElementById("list"); let ready = 20, busy = false;
  const draw = () => { list.style.height = ready * 150 + "px"; list.innerHTML = "";
    for (let i = 0; i < ready; i++) if (i * 150 > scrollY - 600 && i * 150 < scrollY + innerHeight + 600) list.insertAdjacentHTML("beforeend",
      '<article data-testid="tweet" style="position:absolute;width:500px;height:140px;transform:translateY(' + i * 150 + 'px)">' +
      '<a href="/someone">name</a> <a href="/someone/status/' + (1000 + i) + '">' + (i % 2 ? "1h" : "<time>1h</time>") + '</a>' +
      '<a href="/someone/status/' + (1000 + i) + '/photo/1">photo</a>' + (i % 2 ? '<article><a href="/other/status/77">2h</a> quoted</article>'
        : '<div role="link"><time>2h</time> quoted</div>') + '</article>'); };
  draw(); onscroll = () => { draw(); if (!busy && ready < 83 && scrollY + innerHeight > ready * 150 - 400) { busy = true;
    setTimeout(() => { ready = Math.min(83, ready + 20); busy = false; draw(); }, 90); } };
</script></body>`;

async function visit(url, html, options = {}, act = null) {
  const page = await browser.newPage({viewport: {width: 1100, height: 700}});
  const asked = [];
  await page.route("**/*", (route) => {
    asked.push(route.request().url());
    return route.fulfill({contentType: "text/html; charset=utf-8", body: '<meta charset="utf-8">' + html});  // WebKit only believes the page
  });
  await page.goto(url);
  await page.evaluate((value) => { window.__contentArchiveOptions = value; }, {...FAST, ...options});
  const saved = options.download === false ? null : page.waitForEvent("download", {timeout: 20000}).catch(() => null);
  const first = await page.evaluate(script);
  if (act) await act(page);
  await page.waitForFunction(() => window.__contentArchive?.status !== "running", null, {timeout: 20000});
  const result = await page.evaluate(() => { const s = window.__contentArchive;
    return {status: s.status, count: s.count, expected: s.expected, links: s.links, message: s.message, text: s.collection && s.text()}; });
  const file = result.count ? await saved : null;
  const text = file ? await readFile(await file.path(), "utf8") : null;
  await page.close();
  return {...result, first, file: file?.suggestedFilename(), saved: text, asked};
}

// Every test has a page of its own, so they run side by side.
describe("favorites.js", {skip, concurrency: Math.min(6, availableParallelism())}, () => {

test("Douyin: the whole growing list with videos, picture posts and articles, nothing from other tabs", async () => {
  const got = await visit("https://www.douyin.com/user/self?showTab=favorite_collection", douyin);
  assert.deepEqual([got.status, got.count, new Set(got.links).size], ["done", 146, 146]);
  assert.equal(got.links[0], "https://www.douyin.com/video/7000000000000000000");
  assert.equal(got.links.filter((link) => link.includes("/note/")).length, 5);
  assert.equal(got.links[32], "https://www.douyin.com/article/7000000000000000032");  // listed, so that it can be reported
  assert.ok(!got.links.some((link) => /9999$|8888$/.test(link)));
  assert.equal(got.message, "已滚到底，共 146 条");
  assert.equal(got.status, "done");
  assert.match(got.file, /^抖音收藏-\d{4}-\d\d-\d\d\.txt$/);
  assert.match(got.saved, /^# collection: 抖音收藏\n# exported: .*146 links, done\nhttps:/);
  assert.equal(got.asked.filter((url) => !url.startsWith("https://www.douyin.com/")).length, 0);
});

test("Douyin: a list that ends without saying so may lack something", async () => {
  const mute = douyin.replace('"暂时没有更多了"', '""');
  assert.notEqual(mute, douyin);
  const again = [];  // the button of the first run still says "没有更多" when the script is started once more
  const got = await visit("https://www.douyin.com/user/self?showTab=favorite_collection", mute, {download: false}, async (page) => {
    await page.waitForFunction(() => window.__contentArchive.status !== "running", null, {timeout: 20000});
    again.push(await page.evaluate(() => window.__contentArchive.message));
    await page.evaluate(script);
    assert.equal(await page.locator("[data-content-archive]").count(), 1);
  });
  for (const message of [again[0], got.message]) assert.match(message, /没有写“没有更多”.*可能还不全/);
  assert.deepEqual([got.status, got.count], ["stopped", 146]);  // nobody can call that complete
});

test("Douyin: a list that turns up late, or fills its frame late, is scrolled all the same", async () => {
  for (const late of [
    douyin.replace("  more(); box.onscroll", '  box.style.display = "none"; setTimeout(() => { box.style.display = ""; more(); }, 400); box.onscroll'),
    douyin.replace("  more(); box.onscroll", '  list.innerHTML = \'<li style="height:220px"><a style="display:block;height:200px" href="/video/7000000000000000000">first</a></li>\'; setTimeout(() => { list.innerHTML = ""; more(); }, 400); box.onscroll'),
  ]) {
    assert.notEqual(late, douyin);
    const got = await visit("https://www.douyin.com/user/self?showTab=favorite_collection", late, {download: false});
    assert.deepEqual([got.status, got.count], ["done", 146]);
  }
});

test("Xiaohongshu: recycled rows keep their token, the hidden link and the other tab stay out", async () => {
  const got = await visit(`https://www.xiaohongshu.com/user/profile/${"a".repeat(24)}?tab=fav&subTab=note`, xiaohongshu);
  assert.deepEqual([got.status, got.count, got.expected], ["done", 57, 57]);
  assert.equal(got.links[3], `https://www.xiaohongshu.com/explore/${"3".padStart(24, "0")}?xsec_token=T3%3D&xsec_source=pc_collect`);
  assert.ok(!got.links.some((link) => /OTHER|share=/.test(link)));
});

test("Xiaohongshu: the page itself knows whether more is to come", async () => {
  const state = (more) => xiaohongshu.replace("<script>", `<script>window.__INITIAL_STATE__ = {user: {noteQueries: {_rawValue: [{hasMore: true}, {_value: {hasMore: ${more}}}]}}};`);
  const url = `https://www.xiaohongshu.com/user/profile/${"a".repeat(24)}?tab=fav&subTab=note`;
  const cut = await visit(url, state(true), {download: false});
  assert.deepEqual([cut.status, cut.count], ["stopped", 57]);
  assert.match(cut.message, /可能还不全/);
  assert.equal((await visit(url, state(false), {download: false})).status, "done");
});

test("Xiaohongshu: notes of the tab before, still sliding out at the start, are no favourites", async () => {
  // The strip starts to move when the script does.
  const sliding = xiaohongshu.replace("left:-1300px", "left:0").replace("<script>", `<script>let state;
    Object.defineProperty(window, "__contentArchive", {get: () => state, set(value) { state = value;
      setTimeout(() => { document.querySelector("a[href*=OTHER]").parentElement.style.left = "-1300px"; }, 30); }});`);
  assert.notEqual(sliding, xiaohongshu);
  const got = await visit(`https://www.xiaohongshu.com/user/profile/${"a".repeat(24)}?tab=fav&subTab=note`, sliding, {download: false});
  assert.deepEqual([got.status, got.count, got.links.filter((link) => link.includes("OTHER")).length], ["done", 57, 0]);
});

test("X: one link per bookmark across pages, no photo or quoted post", async () => {
  const got = await visit("https://x.com/i/bookmarks", x);
  assert.deepEqual([got.status, got.count], ["done", 83]);
  assert.deepEqual([got.links[0], got.links[82]], ["https://x.com/someone/status/1000", "https://x.com/someone/status/1082"]);
});

test("X: the bookmarks moved into the history page, next to the likes, and folders have an address of their own", async () => {
  for (const place of ["/i/history", "/i/history/bookmarks/1900000000000000001", "/i/bookmarks/1900000000000000001"]) {
    const got = await visit("https://x.com" + place, x, {download: false});
    assert.deepEqual([place, got.status, got.count], [place, "done", 83]);
  }
  const likes = await visit("https://x.com/i/history/likes", x, {download: false});
  assert.deepEqual([likes.status, likes.count], ["error", 0]);
  const left = await visit("https://x.com/i/history", x, {download: false}, async (page) => {
    await page.waitForFunction(() => window.__contentArchive.count > 0);
    await page.evaluate(() => { history.pushState({}, "", "/i/history/likes"); onscroll = null;
      document.getElementById("list").innerHTML = '<article><a href="/liked/status/99">1h</a></article>'; });
  });
  assert.equal(left.status, "stopped");
  assert.ok(left.count > 0 && !left.links.some((link) => link.includes("liked")));
});

test("A page without the list, as shown before signing in, gives nothing instead of the links in its footer", async () => {
  const got = await visit("https://www.douyin.com/user/self?showTab=favorite_collection", `<body>${footer}</body>`, {download: false});
  assert.deepEqual([got.status, got.count], ["done", 0]);
  assert.match(got.message, /登录/);
});

// The next page takes its time, longer than several looks at the end of the list.
const slow = x.replace("setTimeout(() => { ready = Math.min(83, ready + 20); busy = false; draw(); }, 90)", "setTimeout(() => { ready = Math.min(83, ready + 20); busy = false; draw(); }, 500)");

test("A slow next page is waited for, an error at the end is not taken for the end", async () => {
  assert.notEqual(slow, x);
  assert.deepEqual([(await visit("https://x.com/i/bookmarks", slow)).count], [83]);
  const broken = x.replace("ready < 83", "ready < 40").replace("draw(); onscroll", 'document.body.insertAdjacentHTML("beforeend", "<p>Something went wrong. Try reloading.</p>"); draw(); onscroll');
  const aside = "<aside><p>" + "Trends for you. ".repeat(60) + "</p></aside>";  // the real page goes on beside and below the list
  const got = await visit("https://x.com/i/bookmarks", broken.replace("</body>", aside + "</body>"));
  assert.deepEqual([got.status, got.count], ["stopped", 40]);
  assert.match(got.message, /加载不出.*不完整/);
});

test("A slow computer draws the rows long after the scrolling, and none of them is passed over", async () => {
  const late = x.replace("onscroll = () => { draw();", "onscroll = () => { clearTimeout(window.late); window.late = setTimeout(draw, 300);");
  assert.notEqual(late, x);
  const got = await visit("https://x.com/i/history", late, {download: false});
  assert.deepEqual([got.status, got.count], ["done", 83]);
  const cards = xiaohongshu.replace("onscroll = draw;", "onscroll = () => { clearTimeout(window.late); window.late = setTimeout(draw, 300); };");
  assert.notEqual(cards, xiaohongshu);
  assert.equal((await visit(`https://www.xiaohongshu.com/user/profile/${"a".repeat(24)}?tab=fav&subTab=note`, cards, {download: false})).count, 57);
});

test("A page that does not draw at all is no complete list", async () => {
  const never = x.replace("onscroll = () => { draw();", "onscroll = () => { clearTimeout(window.late); window.late = setTimeout(draw, 9000);");
  assert.notEqual(never, x);
  const got = await visit("https://x.com/i/history", never, {download: false});
  assert.equal(got.status, "stopped");
  assert.match(got.message, /没来得及把内容显示出来.*不完整/);
});

test("X: as long as the page shows that it is loading, the list has not ended", async () => {
  const waiting = (ms) => x.replace("busy = true;", `busy = true;
    document.body.insertAdjacentHTML("beforeend", '<div role="progressbar" style="width:26px;height:26px"></div>');`)
    .replace("setTimeout(() => { ready = Math.min(83, ready + 20); busy = false; draw(); }, 90)",
      `setTimeout(() => { document.querySelector("[role=progressbar]").remove(); ready = Math.min(83, ready + 20); busy = false; draw(); }, ${ms})`);
  const got = await visit("https://x.com/i/history", waiting(2500), {download: false});
  assert.deepEqual([got.status, got.count], ["done", 83]);
  const never = await visit("https://x.com/i/history", waiting(1e6), {download: false});
  assert.deepEqual([never.status, never.count], ["stopped", 20]);
  assert.match(never.message, /加载不出.*不完整/);
});

test("Signs the page keeps at hand but does not show mean nothing", async () => {
  const url = `https://www.xiaohongshu.com/user/profile/${"a".repeat(24)}?tab=fav&subTab=note`;
  // The real page of Xiaohongshu: its spinner stays below the last row, made invisible.
  const signs = ['<div style="visibility:hidden;height:40px"><span>加载中</span></div>',
    '<div style="opacity:0;height:40px"><div><p>加载失败，点击重试</p></div></div>',
    '<div style="visibility:hidden"><div id="captcha_box" style="position:fixed;top:50px;width:380px;height:380px">verify</div></div>'];
  await Promise.all(signs.map(async (sign) => {
    const got = await visit(url, xiaohongshu.replace("</div><script>", `</div>${sign}<script>`), {download: false});
    assert.deepEqual([sign, got.status, got.count], [sign, "done", 57]);
  }));
  // The end of a list is written down from the start, and shown at the end.
  const early = douyin.replace('<div id="end"></div>', '<div id="end" style="visibility:hidden">暂时没有更多了</div>')
    .replace('.textContent = "暂时没有更多了"', '.style.visibility = "visible"')
    .replace("}, 90);", "}, 500);");
  assert.ok(early.includes("}, 500)") && early.includes("style.visibility"));
  const got = await visit("https://www.douyin.com/user/self?showTab=favorite_collection", early, {download: false});
  assert.deepEqual([got.status, got.count], ["done", 146]);
});

test("X: in a tab nobody sees nothing loads. The run waits for the user to come back", async () => {
  let words = "";
  const got = await visit("https://x.com/i/history", x, {download: false}, async (page) => {
    await page.waitForFunction(() => window.__contentArchive.count > 0);
    const before = await page.evaluate(() => { Object.defineProperty(document, "hidden", {value: true, configurable: true}); window.scrolled = onscroll; onscroll = null; return window.__contentArchive.count; });
    await page.waitForTimeout(3000);  // longer than the end of a list takes
    words = await page.evaluate(() => { const s = window.__contentArchive; delete document.hidden; onscroll = window.scrolled; return `${s.status} ${s.message}`; });
    assert.ok(before < 83);
  });
  assert.match(words, /^running .*后台/);
  assert.deepEqual([got.status, got.count], ["done", 83]);
});

// The real page of X: posts, the error and its button all stand in the same section. The button loads the rest.
const failing = (times) => x.replace('<main id="list" style="position:relative"></main>',
  '<main><section role="region"><div id="list" style="position:relative"></div><div id="end"></div></section></main>')
  .replace("let ready = 20, busy = false;", `let ready = 20, busy = false, fails = ${times}; window.clicks = 0;`)
  .replace("setTimeout(() => { ready = Math.min(83, ready + 20); busy = false; draw(); }, 90)", `setTimeout(() => {
    if (ready < 60 || fails <= 0) { ready = Math.min(83, ready + 20); busy = false; draw(); return; }
    document.getElementById("end").innerHTML = '<div data-testid="cellInnerDiv"><span>出错了。请尝试重新加载。</span><button><span>重试</span></button></div>';
    document.querySelector("#end button").onclick = () => { window.clicks++; fails--; document.getElementById("end").innerHTML = ""; busy = false; onscroll(); };
  }, 90)`);

test("X: a list that broke off is loaded on with the button of the page", async () => {
  let clicks = 0;
  const count = async (page) => { await page.waitForFunction(() => window.__contentArchive.status !== "running", null, {timeout: 20000}); clicks = await page.evaluate(() => window.clicks); };
  const once = await visit("https://x.com/i/history", failing(2), {download: false}, count);
  assert.deepEqual([once.status, once.count, clicks], ["done", 83, 2]);
  const never = await visit("https://x.com/i/history", failing(1e9), {download: false}, count);
  assert.deepEqual([never.status, never.count], ["stopped", 60]);
  assert.match(never.message, /加载不出.*不完整/);
  assert.ok(clicks >= 3 && clicks <= 8, String(clicks));
});

test("X: a list that broke off is recognised in every language", async () => {
  const strange = failing(2).replace("出错了。请尝试重新加载。", "Щось пішло не так.").replace("重试", "Повторити");
  assert.notEqual(strange, failing(2));
  assert.deepEqual([(await visit("https://x.com/i/history", strange, {download: false})).count], [83]);
  const never = await visit("https://x.com/i/history", failing(1e9).replace("出错了。请尝试重新加载。", "Щось пішло не так.").replace("重试", "Повторити"), {download: false});
  assert.deepEqual([never.status, never.count], ["stopped", 60]);
});

test("A check for robots right at the start is named as the reason", async () => {
  const got = await visit("https://www.douyin.com/user/self?showTab=favorite_collection",
    '<body><div id="captcha_container" style="position:fixed;top:50px;width:380px;height:380px">verify</div></body>', {download: false});
  assert.deepEqual([got.status, got.count], ["stopped", 0]);
  assert.match(got.message, /验证/);
});

test("A check for robots ends the run instead of passing for the end of the list", async () => {
  const got = await visit("https://www.douyin.com/user/self?showTab=favorite_collection", douyin, {download: false}, async (page) => {
    await page.waitForFunction(() => window.__contentArchive.count > 20);
    await page.evaluate(() => { document.querySelector(".route-scroll-container").onscroll = null;
      document.body.insertAdjacentHTML("beforeend", '<div id="captcha_container" style="position:fixed;top:50px;width:380px;height:380px">verify</div>'); });
  });
  assert.equal(got.status, "stopped");
  assert.ok(got.count < 146);
  assert.match(got.message, /验证.*不完整/);
});

test("A bookmark that talks about errors is no error", async () => {
  const words = x.replace("name</a>", "name</a> <p>Something went wrong with my build</p>");
  assert.notEqual(words, x);
  assert.deepEqual([(await visit("https://x.com/i/bookmarks", words)).status], ["done"]);
});

test("A click on the tab next to the favourites ends the run as well", async () => {
  const got = await visit("https://www.douyin.com/user/self?showTab=favorite_collection", douyin, {}, async (page) => {
    await page.waitForFunction(() => window.__contentArchive.count > 0);
    await page.evaluate(() => { history.pushState({}, "", "/user/self?showTab=like");
      document.getElementById("list").innerHTML = '<li style="height:100px"><a style="display:block;height:90px" href="/video/7111111111111111111">liked</a></li>'; });
  });
  assert.equal(got.status, "stopped");
  assert.ok(got.count > 0 && !got.links.some((link) => link.includes("7111111111111111111")));
});

test("Leaving the page ends the run, and nothing of the next page gets into the list", async () => {
  const got = await visit("https://x.com/i/bookmarks", x, {}, async (page) => {
    await page.waitForFunction(() => window.__contentArchive.count > 0);
    await page.evaluate(() => { history.pushState({}, "", "/home"); onscroll = null;
      document.getElementById("list").innerHTML = '<article><a href="/stranger/status/99">1h</a></article>'; });
  });
  assert.equal(got.status, "stopped");
  assert.match(got.message, /切走/);
  assert.ok(got.count > 0 && !got.links.some((link) => link.includes("stranger")));
});

test("A wrong page is refused, and a run can be ended early without losing what it has", async () => {
  const wrong = await visit("https://www.douyin.com/user/self?showTab=post", douyin, {download: false});
  assert.deepEqual([wrong.status, wrong.count], ["error", 0]);
  assert.match(wrong.message, /favorite_collection/);
  const early = await visit("https://x.com/i/bookmarks", x, {pause: 300}, async (page) => {
    await page.waitForFunction(() => window.__contentArchive.count > 0);
    await page.getByRole("button", {name: /点这里停止/}).click();
  });
  assert.equal(early.status, "stopped");
  assert.ok(early.count > 0 && early.count < 83);
  assert.match(early.saved, /stopped\n/);
});

});
