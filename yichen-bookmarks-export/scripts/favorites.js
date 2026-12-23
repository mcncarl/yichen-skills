/* 收藏导出：把你自己的收藏整理成一份链接清单。

   在已经登录、已经打开收藏页的浏览器里运行。它只滚动这个页面、收集作品链接，
   页面自己说加载出错时点一下它的“重试”。不发送任何数据，不读取登录信息，也不改动你的收藏。

   运行后看 window.__contentArchive：
     status  running / done / stopped / error
     count   已收集的条数          expected  页面上写的总数（有的页面不写）
     text()  链接清单              stop()    提前结束        download()  保存成文件
   选项放在 window.__contentArchiveOptions：{download: false, minutes: 60, anyPage: false} */
(() => {
  "use strict";
  const options = {download: true, minutes: 60, anyPage: false, settle: 1500, stall: 300, ...window.__contentArchiveOptions};

  const SITES = {
    douyin: {
      name: "抖音收藏", host: /(^|\.)douyin\.com$/, pause: 900, card: "li", end: /没有更多/,
      page: "https://www.douyin.com/user/self?showTab=favorite_collection",
      here: () => /^\/user\//.test(location.pathname) && /favorite/.test(location.search),
      find: () => document.querySelectorAll('a[href*="/video/"],a[href*="/note/"],a[href*="/article/"]'),
      read(url) {
        const found = /\/(video|note|article)\/(\d{6,24})(?:\/|$)/.exec(url.pathname);
        return found && {id: found[2], link: `https://www.douyin.com/${found[1]}/${found[2]}`};
      },
    },
    xiaohongshu: {
      name: "小红书收藏", host: /(^|\.)(xiaohongshu|rednote)\.com$/, pause: 1600, card: "section",  // quick scrolling brings up a security check
      page: "https://www.xiaohongshu.com/ （点右下角“我”，再点“收藏”）",
      here: () => /^\/user\/profile\//.test(location.pathname) && /tab=fav/.test(location.search),
      find: () => document.querySelectorAll('a[href*="/explore/"],a[href*="/user/profile/"],a[href*="/discovery/item/"]'),
      read(url) {
        const found = /\/(?:explore|discovery\/item|user\/profile\/[0-9a-f]{24})\/([0-9a-f]{24})(?:\/|$)/i.exec(url.pathname);
        if (!found) return null;
        const kept = new URLSearchParams();
        for (const name of ["xsec_token", "xsec_source"]) if (url.searchParams.get(name)) kept.set(name, url.searchParams.get(name));
        return {id: found[1].toLowerCase(), link: `https://www.xiaohongshu.com/explore/${found[1].toLowerCase()}${kept.size === 0 ? "" : "?" + kept}`,
          weak: !kept.get("xsec_token")};
      },
      // The page keeps a note for every tab whether more is to come. The favourites are the second one.
      more() {
        const raw = (value) => value?._rawValue ?? value?._value ?? value;
        return raw(raw(window.__INITIAL_STATE__?.user?.noteQueries)?.[1])?.hasMore;
      },
      expected: () => [...document.querySelectorAll("div,span")].filter((e) => !e.children.length && shown(e))
        .map((e) => /^笔记\s*[・·]\s*(\d+)$/.exec(e.textContent.trim())).find(Boolean)?.[1],
    },
    x: {
      name: "X 书签", host: /(^|\.)(x|twitter)\.com$/, pause: 900, card: "article",
      page: "https://x.com/i/bookmarks",
      // Since late 2026 the bookmarks are a tab of the history page. The likes are the tab next to it.
      here: () => /^\/i\/(history\/?$|(history\/)?bookmarks(\/|$))/.test(location.pathname),
      // The first link of a post that leads to a post is its own time stamp. Photos and quoted posts come later.
      find: () => [...document.querySelectorAll("article")].filter((a) => !a.parentElement.closest("article"))
        .map((a) => [...a.querySelectorAll('a[href*="/status/"]')].find((l) => /\/status\/\d+\/?$/.test(l.pathname))).filter(Boolean),
      read(url) {
        const found = /^\/([A-Za-z0-9_]{1,15})\/status\/(\d{1,20})/.exec(url.pathname);
        return found && {id: found[2], link: `https://x.com/${found[1]}/status/${found[2]}`};
      },
      // When the next part does not load, the list ends with a cell that holds no post but a button, in any language.
      again() {
        const column = document.querySelector('[data-testid="primaryColumn"]') || document;
        const last = [...column.querySelectorAll('[data-testid="cellInnerDiv"]')].pop();
        return last && !last.querySelector("article") && last.querySelector("button");
      },
    },
  };

  // The part of the page that the frames around an element leave open. What a list has scrolled away still counts.
  function opening(element, known) {
    if (!element || element === document.body || element === document.documentElement) return [0, innerWidth, -Infinity, Infinity];
    if (!known.has(element)) {
      const {overflowX, overflowY} = getComputedStyle(element), box = element.getBoundingClientRect();
      let [left, right, top, bottom] = opening(element.parentElement, known);
      if (overflowX !== "visible") [left, right] = [Math.max(left, box.left), Math.min(right, box.right)];
      if (/hidden|clip/.test(overflowY)) [top, bottom] = [Math.max(top, box.top), Math.min(bottom, box.bottom)];
      known.set(element, [left, right, top, bottom]);
    }
    return known.get(element);
  }

  // Lists of other tabs stay in the page: without size, pushed out sideways, or cut off by the frame around them.
  // Footers link to works of strangers.
  function shown(element, known = new Map()) {
    const box = element.getBoundingClientRect(), [left, right, top, bottom] = opening(element.parentElement, known);
    return Math.min(box.right, right) - Math.max(box.left, left) > 1 && Math.min(box.bottom, bottom) - Math.max(box.top, top) > 1
      && !element.closest("footer,header,nav,aside");
  }

  function scroller(start) {
    for (let e = start; e && e !== document.body; e = e.parentElement) {
      if (e.scrollHeight > e.clientHeight + 40 && /auto|scroll|overlay/.test(getComputedStyle(e).overflowY)) return e;
    }
    return document.scrollingElement || document.documentElement;
  }

  if (window.__contentArchive?.status === "running") return "已经在收集了，看 window.__contentArchive.count";

  const site = Object.values(SITES).find((one) => one.host.test(location.hostname) || one.name === options.site);
  const found = new Map();
  const state = window.__contentArchive = {
    status: "running", collection: site?.name, message: "", expected: null,
    get count() { return found.size; },
    get links() { return [...found.values()].map((one) => one.link); },
    text() {
      return [`# collection: ${site.name}`, `# exported: ${new Date().toISOString()}, ${found.size} links, ${state.status}`, ...state.links, ""].join("\n");
    },
    stop() { if (state.status === "running") state.status = "stopped"; },
    download() {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([state.text()], {type: "text/plain"}));
      link.download = `${site.name.replace(/\s/g, "")}-${new Date().toLocaleDateString("sv")}.txt`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    },
  };

  function fail(message) {
    state.status = "error";
    state.message = message;
    console.warn("[收藏导出] " + message);
    return message;
  }
  if (!site) return fail("这里不是抖音、小红书或 X 的页面。");
  if (!options.anyPage && !site.here()) return fail(`请先打开你的${site.name}页再运行：${site.page}`);

  function collect() {
    const known = new Map();
    let first = null;
    for (const anchor of site.find()) {
      const one = site.read(new URL(anchor.getAttribute("href"), location.href));
      const news = one && (!found.has(one.id) || (found.get(one.id).weak && !one.weak));
      if (!one || (first && !news) || !shown(anchor, known)) continue;
      first = first || anchor;
      if (news) found.set(one.id, one);
    }
    state.expected = Number(site.expected?.()) || state.expected;
    return first;
  }

  for (const earlier of document.querySelectorAll("[data-content-archive]")) earlier.remove();
  const badge = document.createElement("button");
  badge.dataset.contentArchive = "";
  badge.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:2147483647;padding:10px 14px;border:0;border-radius:8px;background:#111;color:#fff;font:14px/1.4 sans-serif;cursor:pointer";
  badge.onclick = () => (state.status === "running" ? state.stop() : badge.remove());
  const show = (text) => { badge.textContent = text; };

  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  // The tab next to the favourites often has the same path, so the page is judged as a whole.
  const start = location.pathname;
  const away = () => location.pathname !== start || (!options.anyPage && !site.here());

  // Pages keep signs in place that nobody sees at the moment, invisible or transparent.
  function visible(element) {
    if (getComputedStyle(element).visibility !== "visible") return false;
    for (let e = element; e; e = e.parentElement) if (getComputedStyle(e).opacity === "0") return false;
    return true;
  }
  // What the page says about its list stands in short lines of their own. A work may talk about errors as well.
  const own = (e) => shown(e) && visible(e) && !e.closest(`${site.card},a,[data-content-archive]`);
  const says = (words) => [...document.querySelectorAll("div,span,p,button")]
    .some((e) => !e.children.length && e.textContent.length < 60 && words.test(e.textContent) && own(e));
  const trouble = () => Boolean(site.again?.()) || says(/出错了|加载失败|点击重试|Something went wrong|Try reloading/i);
  const loading = () => says(/^\s*(正在)?加载中/) || [...document.querySelectorAll("[role=progressbar]")].some(own);
  const over = () => Boolean(site.end) && says(site.end);
  const retry = () => site.again?.() || [...document.querySelectorAll("button,[role=button]")]
    .find((e) => /^(重试|点击重试|重新加载|Retry|Try again)$/i.test(e.textContent.trim()) && own(e));
  // Behind a check for robots nothing loads any more. It is up to the user.
  const wall = () => [...document.querySelectorAll('iframe[src*="captcha" i],iframe[src*="verify" i],[id*="captcha" i],[class*="captcha" i]')]
    .some((e) => e.getBoundingClientRect().width > 150 && e.getBoundingClientRect().height > 100 && visible(e));

  // A slow next page looks like the end of the list. It is the end after about half a minute without anything new, in which
  // the page neither was loading nor reported an error. Pages that write down their end are believed at once.
  const PATIENCE = 8;
  async function rest(seconds) {
    const end = Date.now() + seconds * 1000 * options.settle / 1500;
    while (state.status === "running" && Date.now() < end) await wait(Math.min(250, options.settle));
  }
  // The works on the screen, or those that stand below a line on it.
  function onScreen(line = 0) {
    const ids = new Set();
    for (const anchor of site.find()) {
      const box = (anchor.closest(site.card) || anchor).getBoundingClientRect();
      const one = box.height > 0 && box.bottom > line && box.top < innerHeight && site.read(new URL(anchor.getAttribute("href"), location.href));
      if (one) ids.add(one.id);
    }
    return ids;
  }
  // In the first frame the page learns that it was scrolled, in the second one it may have drawn.
  const frame = () => Promise.race([new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))), wait(2000)]);

  // Long lists only draw what is near the screen, and a slow computer draws it late. Going on too early would pass works over.
  // So every step leaves a third of the screen as it was: a work has to stand there before, and it has to be seen afterwards.
  // Gives back whether that worked out.
  let list = null;
  async function step() {
    const far = Math.max(200, list.clientHeight * 0.7);
    const going = () => state.status === "running" && !away();
    const toEnd = () => list.scrollHeight - list.clientHeight - list.scrollTop <= far;
    let stay = onScreen(far);
    for (let n = 0; n < 12 && going() && found.size && !stay.size && !toEnd(); n++) {
      await wait(options.pause || site.pause);
      await frame();
      collect();
      stay = onScreen(far);
    }
    const linked = !found.size || toEnd() ? () => true : () => [...onScreen()].some((id) => stay.has(id));
    list.scrollTop += far;
    await frame();
    for (let n = 0; n < 12 && going() && !linked(); n++) {
      if (n === 6) list.scrollTop -= list.clientHeight * 0.4;
      await wait(options.pause || site.pause);
      await frame();
    }
    return !going() || linked();
  }

  async function run() {
    const end = Date.now() + options.minutes * 60000;
    let why = "", quiet = 0, broken = 0;
    const stop = (reason) => { state.stop(); why = reason; };
    document.body.append(badge);
    show("收藏导出：开始收集");
    await wait(options.settle);  // right after a click on the tab, the list of the tab before is still on its way out
    let moved = Date.now(), furthest = 0;
    list = scroller(collect());
    list.scrollTop = 0;
    await wait(options.settle);
    while (state.status === "running" && quiet < PATIENCE) {
      if (away()) stop("页面被切走了，");  // links of another page or tab are none of the user's favourites
      else if (wall()) stop("页面要求先做验证，请自己完成后再运行一次，");
      else if (Date.now() > end) stop(`到了 ${options.minutes} 分钟的上限，`);
      else if (Date.now() - moved > options.stall * 1000) stop("等了几分钟，页面一直加载不出下一页，过一会儿刷新了再运行一次，");
      if (state.status !== "running") break;
      if (document.hidden) {  // browsers do not draw and load what nobody sees. That must not pass for the end
        state.message = "标签页在后台，切回来才会继续";
        [quiet, moved] = [0, Date.now()];
        await wait(options.settle);
        continue;
      }
      state.message = "";
      const before = found.size, first = collect();
      const holder = first ? scroller(first) : list;  // the frame of a list only scrolls once the list has outgrown it
      if (holder !== list) [list, furthest] = [holder, 0];
      show(`收藏导出：已收集 ${found.size} 条，点这里停止`);
      const bottom = list.scrollTop + list.clientHeight >= list.scrollHeight - 5;
      // Some lists only load on a new arrival at the end. In between they are left in peace, since scrolling delays drawing.
      if (bottom && quiet % 2) list.scrollTop -= Math.min(300, list.clientHeight / 2);
      await wait(bottom ? options.settle * (1 + quiet / 2) : options.pause || site.pause);
      if (!away()) collect();  // what was drawn in the meantime, before it is taken away again
      if (!await step()) stop("电脑太卡，页面没来得及把内容显示出来，关掉一些程序再运行一次，");
      await wait(bottom ? options.settle / 3 : 0);
      if (!away()) collect();
      const reach = list.scrollTop + list.clientHeight;
      if (found.size > before) broken = 0;
      if (found.size > before || reach > furthest + 5) {  // a notice that comes and goes also changes the height, but only once
        [quiet, moved, furthest] = [0, Date.now(), Math.max(furthest, reach)];
      } else if (!bottom) {
        quiet = 0;
      } else if (trouble()) {
        const seconds = Math.min(60, 5 * 2 ** broken++);
        show(`收藏导出：页面加载出错，${seconds} 秒后重试，已收集 ${found.size} 条`);
        await rest(seconds);
        if (state.status === "running" && !away()) retry()?.click();
        await wait(options.settle);
        quiet = 0;
      } else if (loading()) {
        quiet = 0;
      } else if (quiet++ && over()) {
        break;
      }
    }
    const unsure = state.status === "running" && found.size && (site.end ? !over() : site.more?.() === true);
    if (state.status === "running") state.status = unsure ? "stopped" : "done";
    const how = unsure ? `已滚到底，但页面${site.end ? "没有写“没有更多”" : "说后面还有"}，可能还不全` : state.status === "done" ? "已滚到底" : why + "清单不完整";
    const all = state.expected && state.expected !== found.size ? `，页面上写的是 ${state.expected} 条` : "";
    state.message = found.size ? `${how}，共 ${found.size} 条${all}`
      : why ? why + "还没有收集到作品" : "没有找到作品，请确认已经登录、收藏已经显示出来";
    show(`收藏导出：${state.message}`);
    console.info("[收藏导出] " + state.message);
    if (options.download && found.size) state.download();
  }
  run().catch((error) => fail(`页面结构和预期不一样：${error.message}`));
  return `开始收集${site.name}，进度看 window.__contentArchive.count`;
})();
