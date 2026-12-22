(function ($) {
	"use strict";

	/* Add to cart from product cards without leaving the page */
	$(document).on("submit", "form.js-add-to-cart", function (e) {
		e.preventDefault();
		var $form = $(this);
		$.ajax({
			type: "POST",
			url: $form.attr("action"),
			data: $form.serialize(),
			headers: { "X-Requested-With": "XMLHttpRequest" },
			success: function (res) {
				showToast(res.message, res.ok);
				if (res.ok) { updateCartCount(res.cart_count); if (res.pixel && window.fbq) { fbq("track", "AddToCart", res.pixel); } }
			},
			error: function () { $form.off("submit").submit(); }
		});
	});

	function updateCartCount(n) {
		var $c = $("#cartCount, .js-cart-count");
		$c.text(n);
		if (n > 0) { $c.show(); } else { $c.hide(); }
	}

	function showToast(msg, ok) { window.showToast(msg, ok === false ? "error" : "success"); }

	/* Auto-submit sort / per-page selects in the shop */
	$(document).on("change", ".js-auto-submit", function () {
		if (document.getElementById("filterForm")) { return; }   /* shop page: handled by the live filter code below */
		this.form.submit();
	});

	/* Product detail: size / finish are required radios; keep selected label styled by theme CSS */
	$(document).on("click", ".js-clear-filters", function () {
		window.location = $(this).data("href");
	});
})(jQuery);

/* ?noanim in the URL disables scroll animations (used for design review screenshots) */
if (location.search.indexOf("noanim") > -1) {
	var st = document.createElement("style");
	st.textContent = ".wow{visibility:visible!important;animation:none!important;opacity:1!important}.text-anime-style-3,.text-anime-style-3 *{opacity:1!important;transform:none!important;visibility:visible!important}.preloader{display:none!important}";
	document.head.appendChild(st);
}

/* Mobile: filters sit behind a button so products show first */
(function () {
	var btn = document.getElementById("filterToggle"), col = document.getElementById("filterCol");
	if (!btn || !col) { return; }
	btn.addEventListener("click", function () {
		var open = col.classList.toggle("open");
		btn.setAttribute("aria-expanded", open ? "true" : "false");
	});
})();

/* Back to top button */
(function () {
	var b = document.getElementById("backToTop");
	if (!b) { return; }
	function toggle() { b.classList.toggle("show", (window.pageYOffset || document.documentElement.scrollTop) > 400); }
	window.addEventListener("scroll", toggle, { passive: true });
	toggle();
	b.addEventListener("click", function () { window.scrollTo({ top: 0, behavior: "smooth" }); });
})();

/* ---------- Login / Register popup ---------- */
(function () {
	var modalEl = document.getElementById("authModal");
	if (!modalEl || !window.bootstrap) { return; }
	var modal = bootstrap.Modal.getOrCreateInstance(modalEl);
	var errBox = document.getElementById("authError");
	var okBox = document.getElementById("authOk");
	var msgEl = document.getElementById("authMsg");
	var titleEl = document.getElementById("authModalTitle");
	var tabsEl = modalEl.querySelector(".auth-tabs");
	var heads = {
		forgot: ["Forgot your password?", "No problem - we will email you a reset link."],
		reset: ["Choose a new password", "Pick a strong password you have not used before."]
	};
	var defaultHead = [titleEl.textContent, msgEl.textContent];
	var nextUrl = "";
	window.openAuthModal = openAuth;

	function cleanCurrentUrl() {
		var u = new URL(window.location.href);
		["auth", "next", "msg", "uid", "token"].forEach(function (k) { u.searchParams.delete(k); });
		return u.pathname + (u.search || "");
	}
	function showTab(tab) {
		modalEl.querySelectorAll(".auth-tab").forEach(function (b) { b.classList.toggle("active", b.dataset.tab === tab); });
		modalEl.querySelectorAll(".auth-pane").forEach(function (p) { p.hidden = p.dataset.pane !== tab; });
		errBox.hidden = true; okBox.hidden = true;
		var head = heads[tab] || defaultHead;
		titleEl.textContent = head[0]; msgEl.textContent = head[1];
		if (tabsEl) { tabsEl.hidden = !!heads[tab]; }
		var first = modalEl.querySelector('.auth-pane[data-pane="' + tab + '"] input:not([type=hidden])');
		if (first) { setTimeout(function () { first.focus(); }, 250); }
	}
	function openAuth(tab, next, message) {
		nextUrl = next || cleanCurrentUrl();
		modalEl.querySelectorAll('input[name="next"]').forEach(function (i) { i.value = nextUrl; });
		if (message) { msgEl.textContent = message; }
		showTab(tab || "login");
		modal.show();
	}

	document.addEventListener("click", function (e) {
		var opener = e.target.closest(".js-open-auth");
		if (opener) { e.preventDefault(); openAuth(opener.dataset.tab, opener.dataset.next, opener.dataset.msg); return; }
		var tabBtn = e.target.closest(".auth-tab");
		if (tabBtn) { showTab(tabBtn.dataset.tab); return; }
		var sw = e.target.closest("[data-switch]");
		if (sw) { e.preventDefault(); showTab(sw.dataset.switch); }
	});

	document.addEventListener("submit", function (e) {
		var form = e.target.closest(".js-auth-form");
		if (!form) { return; }
		e.preventDefault();
		var btn = form.querySelector(".auth-submit");
		var label = btn.textContent;
		btn.disabled = true; btn.textContent = "Please wait...";
		fetch(form.action, { method: "POST", body: new FormData(form), credentials: "same-origin",
			headers: { "X-Requested-With": "XMLHttpRequest" } })
			.then(function (r) { return r.json(); })
			.then(function (d) {
				if (d.ok && d.redirect) { window.location.href = d.redirect; }
				else if (d.ok) { okBox.textContent = d.message; okBox.hidden = false; errBox.hidden = true; btn.disabled = false; btn.textContent = label; }
				else {
					if (d.tab && d.tab !== form.dataset.pane) { showTab(d.tab); }
					okBox.hidden = true; errBox.textContent = d.error; errBox.hidden = false; btn.disabled = false; btn.textContent = label; }
			})
			.catch(function () {
				errBox.textContent = "Something went wrong. Please try again."; errBox.hidden = false;
				btn.disabled = false; btn.textContent = label;
			});
	});

	/* opened automatically when a page needs login (?auth=login&next=/path) */
	var params = new URLSearchParams(window.location.search);
	if (params.get("auth")) {
		var msgs = { wishlist: "Please log in to save items to your wishlist.", review: "Please log in to review a product you have purchased.", checkout: "Please log in or create an account to place your order. Your cart will be kept." };
		var msg = msgs[params.get("msg")] || null;
		window.addEventListener("load", function () {
			setTimeout(function () {
				openAuth(params.get("auth"), params.get("next"), msg);
				if (params.get("auth") === "reset") {
					modalEl.querySelector('input[name="uid"]').value = params.get("uid") || "";
					modalEl.querySelector('input[name="token"]').value = params.get("token") || "";
				}
			}, 400);
		});
	}
})();

/* ---------- Home hero carousel ---------- */
(function () {
	var el = document.querySelector(".hero-swiper");
	if (!el || !window.Swiper) { return; }
	new Swiper(el, {
		loop: true, speed: 900, effect: "fade", fadeEffect: { crossFade: true },
		autoplay: { delay: 6000, disableOnInteraction: false, pauseOnMouseEnter: true },
		pagination: { el: ".hero-pagination", clickable: true },
		navigation: { nextEl: ".hero-next", prevEl: ".hero-prev" }
	});
})();

/* ---------- Shop: filters apply instantly on click (no page reload) ---------- */
(function () {
	var form = document.getElementById("filterForm");
	var box = document.querySelector(".product-item-list-box");
	if (!form || !box || !window.fetch) { return; }
	var FILTER_KEYS = ["category", "collection", "stone", "material", "min_price", "max_price", "in_stock", "page"];
	var busy = null;

	function filterUrl() {
		var params = new URLSearchParams(window.location.search);
		FILTER_KEYS.forEach(function (k) { params.delete(k); });
		new FormData(form).forEach(function (v, k) {
			if (FILTER_KEYS.indexOf(k) > -1 && String(v).trim() !== "") { params.append(k, v); }
		});
		var qs = params.toString();
		return window.location.pathname + (qs ? "?" + qs : "");
	}

	function load(url, scrollTop) {
		if (busy) { busy.abort(); }
		busy = new AbortController();
		box.classList.add("is-loading");
		fetch(url, { headers: { "X-Requested-With": "XMLHttpRequest" }, signal: busy.signal, credentials: "same-origin" })
			.then(function (r) { return r.text(); })
			.then(function (html) {
				var doc = new DOMParser().parseFromString(html, "text/html");
				var fresh = doc.querySelector(".product-item-list-box");
				if (!fresh) { window.location.href = url; return; }
				box.innerHTML = fresh.innerHTML;
				box.querySelectorAll(".wow").forEach(function (el) { el.classList.remove("wow"); el.style.visibility = "visible"; });
				var h1 = doc.querySelector(".page-header-box h1"), cur = document.querySelector(".page-header-box h1");
				if (h1 && cur) { cur.textContent = h1.textContent; }
				window.history.pushState({ shop: true }, "", url);
				box.classList.remove("is-loading");
				if (scrollTop) {
					var top = box.getBoundingClientRect().top + window.pageYOffset - 110;
					window.scrollTo({ top: top, behavior: "smooth" });
				}
			})
			.catch(function (e) { if (e.name !== "AbortError") { window.location.href = url; } });
	}

	/* click a checkbox -> filter right away */
	form.addEventListener("change", function (e) {
		if (e.target.matches("input[type=checkbox]")) { load(filterUrl(), false); }
	});
	/* price range: apply when the field loses focus / Enter / Apply button */
	form.addEventListener("submit", function (e) { e.preventDefault(); load(filterUrl(), false); });
	form.addEventListener("change", function (e) {
		if (e.target.matches("input[type=number]")) { load(filterUrl(), false); }
	});

	/* sort / per-page selects and pagination links inside the product area */
	box.addEventListener("change", function (e) {
		var sel = e.target.closest(".js-auto-submit");
		if (!sel || !sel.form) { return; }
		var qs = new URLSearchParams(new FormData(sel.form)).toString();
		load(window.location.pathname + "?" + qs, false);
	});
	box.addEventListener("click", function (e) {
		var a = e.target.closest(".pagination-box a");
		if (!a) { return; }
		e.preventDefault();
		load(window.location.pathname + a.getAttribute("href"), true);
	});
	window.addEventListener("popstate", function () { window.location.reload(); });
})();

/* ---------- Header user menu (click for touch, hover for desktop) ---------- */
(function () {
	var box = document.querySelector(".header-user");
	if (!box) { return; }
	var btn = box.querySelector(".user-toggle");
	btn.addEventListener("click", function (e) {
		e.stopPropagation();
		var open = box.classList.toggle("open");
		btn.setAttribute("aria-expanded", open ? "true" : "false");
	});
	document.addEventListener("click", function (e) { if (!box.contains(e.target)) { box.classList.remove("open"); btn.setAttribute("aria-expanded", "false"); } });
	document.addEventListener("keydown", function (e) { if (e.key === "Escape") { box.classList.remove("open"); } });
})();

/* ---------- Toast notifications: slide in on the right, disappear after 3 seconds ---------- */
(function () {
	var DURATION = 3000;
	var stack = document.getElementById("toastStack");
	if (!stack) { return; }
	var ICONS = { success: "fa-circle-check", error: "fa-circle-exclamation", warning: "fa-triangle-exclamation", info: "fa-circle-info" };

	function arm(el) {
		var timer, remaining = DURATION, started;
		function close() {
			clearTimeout(timer);
			el.classList.remove("show");
			el.classList.add("hide");
			setTimeout(function () { if (el.parentNode) { el.parentNode.removeChild(el); } }, 350);
		}
		function start() { started = Date.now(); timer = setTimeout(close, remaining); el.style.setProperty("--toast-ms", remaining + "ms"); el.classList.remove("paused"); }
		function pause() { clearTimeout(timer); remaining -= Date.now() - started; el.classList.add("paused"); }
		el.addEventListener("mouseenter", pause);
		el.addEventListener("mouseleave", start);
		el.querySelector(".toast-close").addEventListener("click", close);
		requestAnimationFrame(function () { el.classList.add("show"); start(); });
	}

	window.showToast = function (message, type) {
		type = ICONS[type] ? type : "info";
		var el = document.createElement("div");
		el.className = "toast-item toast-" + type;
		el.setAttribute("role", "status");
		el.innerHTML = '<span class="toast-icon"><i class="fa-solid ' + ICONS[type] + '"></i></span><span class="toast-text"></span>' +
			'<button type="button" class="toast-close" aria-label="Dismiss">&times;</button><span class="toast-bar"></span>';
		el.querySelector(".toast-text").textContent = message;
		stack.appendChild(el);
		arm(el);
	};

	Array.prototype.forEach.call(stack.querySelectorAll(".toast-item"), arm);
})();

/* ---------- Sale countdown timers ---------- */
(function () {
	var timers = document.querySelectorAll(".js-countdown");
	if (!timers.length) { return; }
	function pad(n) { return (n < 10 ? "0" : "") + n; }
	function tick() {
		var now = Date.now();
		Array.prototype.forEach.call(timers, function (el) {
			var left = new Date(el.dataset.end).getTime() - now;
			if (isNaN(left)) { return; }
			if (left <= 0) { el.textContent = "ended"; return; }
			var d = Math.floor(left / 86400000), h = Math.floor(left % 86400000 / 3600000),
				m = Math.floor(left % 3600000 / 60000), s = Math.floor(left % 60000 / 1000);
			el.textContent = (d ? d + "d " : "") + pad(h) + ":" + pad(m) + ":" + pad(s);
		});
	}
	tick(); setInterval(tick, 1000);
})();

/* ---------- Home: category tabs, snap-scroll strips, load more ---------- */
(function () {
	/* tabs */
	var tabs = document.querySelectorAll(".cat-tab");
	Array.prototype.forEach.call(tabs, function (btn) {
		btn.addEventListener("click", function () {
			Array.prototype.forEach.call(tabs, function (b) { b.classList.toggle("active", b === btn); });
			Array.prototype.forEach.call(document.querySelectorAll(".tab-panel"), function (p) { p.classList.toggle("active", p.id === btn.dataset.tab); });
		});
	});
	/* strip arrows */
	Array.prototype.forEach.call(document.querySelectorAll(".strip-btn"), function (btn) {
		btn.addEventListener("click", function () {
			var strip = document.getElementById("newStrip");
			if (strip) { strip.scrollBy({ left: (btn.dataset.strip === "next" ? 1 : -1) * Math.max(strip.clientWidth * 0.8, 260), behavior: "smooth" }); }
		});
	});
	/* load more */
	var more = document.getElementById("loadMore"), grid = document.getElementById("exploreGrid");
	if (more && grid) {
		more.addEventListener("click", function () {
			more.disabled = true; var label = more.textContent; more.textContent = "Loading...";
			fetch(more.dataset.url + "?page=" + more.dataset.next, { headers: { "X-Requested-With": "XMLHttpRequest" }, credentials: "same-origin" })
				.then(function (r) { return r.json(); })
				.then(function (d) {
					var tmp = document.createElement("div"); tmp.innerHTML = d.html;
					Array.prototype.forEach.call(tmp.querySelectorAll(".wow"), function (el) { el.classList.remove("wow"); el.style.visibility = "visible"; });
					while (tmp.firstChild) { grid.appendChild(tmp.firstChild); }
					more.dataset.next = d.next; more.disabled = false; more.textContent = label;
					if (!d.has_more) { more.parentNode.removeChild(more); }
				})
				.catch(function () { more.disabled = false; more.textContent = label; });
		});
	}
})();

/* ---------- Wishlist heart on cards: no page reload ---------- */
document.addEventListener("submit", function (e) {
	var form = e.target.closest("form.js-wishlist");
	if (!form) { return; }
	e.preventDefault();
	var btn = form.querySelector("button");
	fetch(form.action, { method: "POST", body: new FormData(form), credentials: "same-origin", headers: { "X-Requested-With": "XMLHttpRequest" } })
		.then(function (r) { return r.json(); })
		.then(function (d) {
			if (d.login) {
				if (window.openAuthModal) { window.openAuthModal("login", window.location.pathname + window.location.search, "Please log in to save items to your wishlist."); }
				return;
			}
			btn.classList.toggle("active", d.added);
			var icon = btn.querySelector("i");
			icon.classList.toggle("fa-solid", d.added); icon.classList.toggle("fa-regular", !d.added);
			document.querySelectorAll("#wishCount, .js-wish-count").forEach(function (c) { c.textContent = d.count; c.style.display = d.count > 0 ? "" : "none"; });
			if (d.added && window.fbq) { fbq("track", "AddToWishlist"); }
			window.showToast(d.message, d.added ? "success" : "info");
		})
		.catch(function () { form.submit(); });
});

/* ---------- Sticky header: soft shadow once the page is scrolled ---------- */
(function () {
	var h = document.querySelector("header.main-header");
	if (!h) { return; }
	function on() { h.classList.toggle("is-stuck", window.scrollY > 60); }
	window.addEventListener("scroll", on, { passive: true });
	on();
})();


/* ---------- Search popup: live suggestions ---------- */
(function () {
	var input = document.getElementById("searchInput");
	var modalEl = document.getElementById("searchModal");
	var box = document.getElementById("searchResults");
	var popular = document.getElementById("searchPopular");
	if (!input || !box) { return; }
	var timer = null, ctrl = null;
	function esc(t) { return String(t).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
	function render(d) {
		var q = encodeURIComponent(d.q);
		if (!d.total) {
			box.innerHTML = '<div class="search-empty"><i class="fa-regular fa-face-frown"></i><p>No jewellery found for <b>' + esc(d.q) + '</b></p><small>Try a simpler word like "chain", "earrings" or "ring", or pick a popular search.</small></div>';
			popular.hidden = false; box.hidden = false; return;
		}
		var html = "";
		if (d.categories.length) {
			html += '<div class="search-cats">' + d.categories.map(function (c) { return '<a href="' + c.url + '"><i class="fa-solid fa-layer-group"></i> ' + esc(c.name) + '</a>'; }).join("") + "</div>";
		}
		html += d.products.map(function (p) {
			return '<a class="search-item" href="' + p.url + '">' +
				(p.image ? '<img src="' + p.image + '" alt="" loading="lazy">' : '<span class="search-noimg"></span>') +
				'<span class="search-info"><b>' + esc(p.name) + '</b><small>' + esc(p.category) + '</small></span>' +
				'<span class="search-price">' + (p.sold_out ? '<em>Sold out</em>' : '&#8377;' + p.price + (p.mrp ? ' <s>&#8377;' + p.mrp + '</s>' : '')) + "</span></a>";
		}).join("");
		html += '<a class="search-all" href="/shop/?q=' + q + '">View all ' + d.total + ' result' + (d.total === 1 ? "" : "s") + ' <i class="fa-solid fa-arrow-right"></i></a>';
		box.innerHTML = html; box.hidden = false; popular.hidden = true;
	}
	input.addEventListener("input", function () {
		clearTimeout(timer);
		var q = input.value.trim();
		if (q.length < 2) { box.hidden = true; popular.hidden = false; return; }
		timer = setTimeout(function () {
			if (ctrl) { ctrl.abort(); }
			ctrl = window.AbortController ? new AbortController() : null;
			fetch(input.dataset.suggestUrl + "?q=" + encodeURIComponent(q), { signal: ctrl ? ctrl.signal : undefined, credentials: "same-origin" })
				.then(function (r) { return r.json(); }).then(render).catch(function () {});
		}, 220);
	});
	if (modalEl) {
		modalEl.addEventListener("shown.bs.modal", function () { input.focus(); input.select(); });
		modalEl.addEventListener("hidden.bs.modal", function () { box.hidden = true; popular.hidden = false; });
	}
})();
