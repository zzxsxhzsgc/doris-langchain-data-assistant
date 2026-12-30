/* 仓语 CANGYU — 落地页交互：导航状态、控制台标签页、数字滚动、滚动揭示 */
(function () {
    "use strict";

    var docEl = document.documentElement;
    docEl.classList.add("js");

    var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    /* ---------- 1. 首屏入场 ---------- */
    function markLoaded() {
        document.body.classList.add("is-loaded");
    }
    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", function () {
            requestAnimationFrame(markLoaded);
        });
    } else {
        requestAnimationFrame(markLoaded);
    }

    /* ---------- 2. 导航：滚过深色首屏后切成浅底 ---------- */
    var nav = document.getElementById("site-nav");
    var darkZones = Array.prototype.slice.call(document.querySelectorAll(".hero, .evidence, .cta"));
    var navTicking = false;

    function updateNav() {
        if (!nav || !darkZones.length) return;
        var navMid = nav.getBoundingClientRect().top + nav.offsetHeight / 2;
        var overDark = darkZones.some(function (zone) {
            var rect = zone.getBoundingClientRect();
            return rect.top <= navMid && rect.bottom >= navMid;
        });
        nav.classList.toggle("is-light", !overDark);
        navTicking = false;
    }
    if (nav && darkZones.length) {
        window.addEventListener("scroll", function () {
            if (!navTicking) {
                navTicking = true;
                requestAnimationFrame(updateNav);
            }
        }, { passive: true });
        window.addEventListener("resize", updateNav);
        updateNav();
    }

    /* ---------- 3. 控制台标签页（点击 + 方向键 / Home / End） ---------- */
    var tabs = Array.prototype.slice.call(document.querySelectorAll(".console-tab"));
    var panels = tabs.map(function (tab) {
        return document.getElementById(tab.getAttribute("aria-controls"));
    });

    function selectTab(index, focusTab) {
        tabs.forEach(function (tab, i) {
            var active = i === index;
            tab.setAttribute("aria-selected", active ? "true" : "false");
            tab.tabIndex = active ? 0 : -1;
            if (panels[i]) panels[i].hidden = !active;
        });
        if (focusTab && tabs[index]) tabs[index].focus();
    }

    tabs.forEach(function (tab, i) {
        tab.addEventListener("click", function () { selectTab(i, false); });
        tab.addEventListener("keydown", function (event) {
            var next = null;
            if (event.key === "ArrowRight" || event.key === "ArrowDown") next = (i + 1) % tabs.length;
            else if (event.key === "ArrowLeft" || event.key === "ArrowUp") next = (i - 1 + tabs.length) % tabs.length;
            else if (event.key === "Home") next = 0;
            else if (event.key === "End") next = tabs.length - 1;
            if (next !== null) {
                event.preventDefault();
                selectTab(next, true);
            }
        });
    });

    /* ---------- 4. 数字滚动（首屏合计 + 底账大数字） ---------- */
    function formatNumber(value, decimals) {
        return Number(value).toLocaleString("en-US", {
            minimumFractionDigits: decimals,
            maximumFractionDigits: decimals
        });
    }

    function countUp(el) {
        if (el.dataset.done === "1") return;
        el.dataset.done = "1";
        var target = parseFloat(el.dataset.count);
        var decimals = parseInt(el.dataset.decimals || "0", 10);
        if (isNaN(target)) return;
        if (reduceMotion) {
            el.textContent = formatNumber(target, decimals);
            return;
        }
        var duration = 1300;
        var start = null;
        function step(ts) {
            if (start === null) start = ts;
            var progress = Math.min((ts - start) / duration, 1);
            var eased = 1 - Math.pow(1 - progress, 4);
            el.textContent = formatNumber(target * eased, decimals);
            if (progress < 1) requestAnimationFrame(step);
            else el.textContent = formatNumber(target, decimals);
        }
        requestAnimationFrame(step);
    }

    var counters = Array.prototype.slice.call(document.querySelectorAll("[data-count]"));

    /* ---------- 5. 滚动揭示（同组元素按顺序错峰） ---------- */
    var revealEls = Array.prototype.slice.call(document.querySelectorAll("[data-reveal]"));

    if ("IntersectionObserver" in window && !reduceMotion) {
        var revealObserver = new IntersectionObserver(function (entries, observer) {
            entries.forEach(function (entry) {
                if (!entry.isIntersecting) return;
                var el = entry.target;
                var parent = el.parentElement;
                var siblings = parent ? Array.prototype.slice.call(parent.children) : [];
                var idx = siblings.indexOf(el);
                var delay = Math.min(Math.max(idx, 0) * 70, 420);
                el.style.setProperty("--reveal-delay", delay + "ms");
                el.classList.add("is-visible");
                observer.unobserve(el);
            });
        }, { threshold: 0.12, rootMargin: "0px 0px -6% 0px" });
        revealEls.forEach(function (el) { revealObserver.observe(el); });
    } else {
        revealEls.forEach(function (el) { el.classList.add("is-visible"); });
    }

    if ("IntersectionObserver" in window && !reduceMotion) {
        var countObserver = new IntersectionObserver(function (entries, observer) {
            entries.forEach(function (entry) {
                if (entry.isIntersecting) {
                    countUp(entry.target);
                    observer.unobserve(entry.target);
                }
            });
        }, { threshold: 0.4 });
        counters.forEach(function (el) { countObserver.observe(el); });
    } else {
        counters.forEach(countUp);
    }
})();
