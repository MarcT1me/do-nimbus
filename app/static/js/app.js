(function () {
  "use strict";
  var BASE = document.body.dataset.base || "";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  // ---------------------------------------------------------------- тема
  $$("[data-theme-toggle]").forEach(function (b) {
    b.addEventListener("click", function () {
      var root = document.documentElement;
      var next = root.dataset.theme === "dark" ? "light" : "dark";
      root.dataset.theme = next;
      localStorage.setItem("theme", next);
    });
  });

  // -------------------------------------------------------- уведомления
  function toast(text, opts) {
    opts = opts || {};
    var el = document.createElement("div");
    el.className = "toast" + (opts.error ? " error" : "");
    el.textContent = text;
    if (opts.action) {
      var a = document.createElement("button");
      a.textContent = opts.action.label;
      a.style.cssText = "margin-left:14px;background:none;border:0;color:#7fb0ff;font-weight:700;cursor:pointer";
      a.onclick = function () { opts.action.run(); el.remove(); };
      el.appendChild(a);
    }
    $("#toasts").appendChild(el);
    if (opts.sticky) return el;
    setTimeout(function () { el.remove(); }, opts.timeout || 3500);
    return el;
  }

  function api(path) {
    return fetch(BASE + path, { method: "POST", headers: { "X-Requested-With": "fetch" } }).then(function (r) {
      if (r.status === 401) { location.href = BASE + "/login"; throw new Error("auth"); }
      if (!r.ok) return r.json().then(function (j) { throw new Error(j.detail || "Ошибка"); });
      return r.json();
    });
  }

  if (!document.body.classList.contains("app-page")) return;
  var view = document.body.className.match(/view-(\w+)/)[1];

  // ----------------------------------------------------- меню профиля
  var menuBtn = $("[data-menu]"), menu = $(".menu");
  menuBtn.addEventListener("click", function (e) { e.stopPropagation(); menu.hidden = !menu.hidden; });
  document.addEventListener("click", function (e) { if (!menu.contains(e.target)) menu.hidden = true; });

  // ----------------------------------------------------------- загрузка
  var input = $("#fileInput");
  $$("[data-upload]").forEach(function (b) { b.addEventListener("click", function () { input.click(); }); });
  input.addEventListener("change", function () { if (input.files.length) upload(input.files); input.value = ""; });

  function upload(files) {
    var list = Array.prototype.filter.call(files, function (f) { return /^image\//.test(f.type) || !f.type; });
    if (!list.length) { toast("Можно загружать только изображения", { error: true }); return; }
    var fd = new FormData();
    list.forEach(function (f) { fd.append("files", f); });

    var t = toast("Загрузка " + list.length + " фото…", { sticky: true });
    var bar = document.createElement("div"); bar.className = "bar"; bar.innerHTML = "<span></span>";
    t.appendChild(bar);

    var xhr = new XMLHttpRequest();
    xhr.open("POST", BASE + "/api/upload");
    xhr.setRequestHeader("X-Requested-With", "fetch");
    xhr.upload.onprogress = function (e) {
      if (e.lengthComputable) bar.firstChild.style.width = Math.round(e.loaded / e.total * 100) + "%";
    };
    xhr.onload = function () {
      t.remove();
      if (xhr.status === 401) { location.href = BASE + "/login"; return; }
      var res = {};
      try { res = JSON.parse(xhr.responseText); } catch (e) { /* ignore */ }
      if (xhr.status !== 200) { toast("Не удалось загрузить (" + xhr.status + ")", { error: true }); return; }
      (res.errors || []).forEach(function (m) { toast(m, { error: true, timeout: 6000 }); });
      if (res.uploaded) {
        toast("Загружено фото: " + res.uploaded);
        setTimeout(function () { location.href = BASE + "/"; }, 600);
      }
    };
    xhr.onerror = function () { t.remove(); toast("Ошибка сети", { error: true }); };
    xhr.send(fd);
  }

  // Перетаскивание файлов в окно
  var dz = $("#dropzone"), depth = 0;
  function hasFiles(e) { return e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types, "Files") >= 0; }
  if (view !== "trash") {
    window.addEventListener("dragenter", function (e) { if (hasFiles(e)) { depth++; dz.classList.add("on"); } });
    window.addEventListener("dragleave", function () { if (--depth <= 0) { depth = 0; dz.classList.remove("on"); } });
    window.addEventListener("dragover", function (e) { if (hasFiles(e)) e.preventDefault(); });
    window.addEventListener("drop", function (e) {
      if (!hasFiles(e)) return;
      e.preventDefault(); depth = 0; dz.classList.remove("on");
      upload(e.dataTransfer.files);
    });
  }

  // ----------------------------------------------------------- плитки
  function tiles() { return $$(".tile"); }

  function setFav(tile, fav) {
    tile.dataset.fav = fav ? "1" : "0";
    tile.classList.toggle("is-fav", fav);
  }

  function toggleFav(tile) {
    return api("/api/photos/" + tile.dataset.id + "/favorite").then(function (r) {
      setFav(tile, r.favorite);
      toast(r.favorite ? "Добавлено в избранное" : "Убрано из избранного");
      if (view === "favorites" && !r.favorite) removeTile(tile);
      return r.favorite;
    }).catch(function (e) { if (e.message !== "auth") toast(e.message, { error: true }); });
  }

  function removeTile(tile) {
    tile.classList.add("removing");
    setTimeout(function () {
      var day = tile.closest(".day");
      tile.remove();
      if (day && !$(".tile", day)) day.remove();
      if (!tiles().length) location.reload();
    }, 250);
  }

  document.addEventListener("click", function (e) {
    var star = e.target.closest("[data-fav-btn]");
    if (star) { e.stopPropagation(); toggleFav(star.closest(".tile")); return; }
    var tile = e.target.closest(".tile");
    if (tile) open(tiles().indexOf(tile));
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && document.activeElement.classList.contains("tile")) open(tiles().indexOf(document.activeElement));
  });

  // ------------------------------------------------------ подтверждение
  var dlg = $("#confirm");
  function confirmBox(title, text, okLabel) {
    $("#cTitle").textContent = title;
    $("#cText").textContent = text;
    $("#cOk").textContent = okLabel || "Удалить";
    dlg.returnValue = "";
    dlg.showModal();
    return new Promise(function (resolve) {
      dlg.addEventListener("close", function h() { dlg.removeEventListener("close", h); resolve(dlg.returnValue === "ok"); });
    });
  }

  var emptyBtn = $("[data-empty-trash]");
  if (emptyBtn) emptyBtn.addEventListener("click", function () {
    confirmBox("Очистить корзину?", "Все фото в корзине будут удалены навсегда. Это действие нельзя отменить.", "Очистить")
      .then(function (ok) { if (ok) api("/api/trash/empty").then(function () { location.reload(); }); });
  });

  // -------------------------------------------------------- просмотрщик
  var viewer = $("#viewer"), img = $("#vImg"), cur = -1;

  function open(i) {
    var list = tiles();
    if (i < 0 || i >= list.length) return;
    cur = i;
    var t = list[i];
    img.src = BASE + "/media/" + t.dataset.id + "/full";
    img.alt = t.dataset.name;
    $("#vName").textContent = t.dataset.name;
    $("#vInfo").textContent = t.dataset.info;
    var fav = $('[data-v="fav"]', viewer);
    if (fav) fav.classList.toggle("on", t.dataset.fav === "1");
    var dl = $('[data-v="download"]', viewer);
    if (dl) dl.href = BASE + "/media/" + t.dataset.id + "/download";
    $('[data-v="prev"]', viewer).disabled = i === 0;
    $('[data-v="next"]', viewer).disabled = i === list.length - 1;
    // предзагрузка соседних
    [i - 1, i + 1].forEach(function (j) { if (list[j]) new Image().src = BASE + "/media/" + list[j].dataset.id + "/full"; });
    if (viewer.hidden) { viewer.hidden = false; document.body.style.overflow = "hidden"; }
  }

  function close() {
    viewer.hidden = true; img.removeAttribute("src"); document.body.style.overflow = "";
    var t = tiles()[cur]; if (t) t.focus({ preventScroll: true });
    cur = -1;
  }

  function afterRemoval(tile) {
    var list = tiles(), idx = list.indexOf(tile);
    removeTile(tile);
    var rest = list.filter(function (x) { return x !== tile; });
    if (!rest.length) { close(); return; }
    setTimeout(function () { open(Math.min(idx, rest.length - 1)); }, 260);
  }

  var actions = {
    close: close,
    prev: function () { open(cur - 1); },
    next: function () { open(cur + 1); },
    fav: function () {
      var t = tiles()[cur];
      toggleFav(t).then(function (f) {
        $('[data-v="fav"]', viewer).classList.toggle("on", !!f);
        if (view === "favorites" && !f) { if (tiles().length <= 1) close(); else setTimeout(function () { open(Math.min(cur, tiles().length - 1)); }, 260); }
      });
    },
    trash: function () {
      var t = tiles()[cur], id = t.dataset.id;
      api("/api/photos/" + id + "/trash").then(function () {
        afterRemoval(t);
        toast("Фото перемещено в корзину", { action: { label: "Отменить", run: function () {
          api("/api/photos/" + id + "/restore").then(function () { location.reload(); });
        } } });
      });
    },
    restore: function () {
      var t = tiles()[cur];
      api("/api/photos/" + t.dataset.id + "/restore").then(function () { afterRemoval(t); toast("Фото восстановлено"); });
    },
    purge: function () {
      var t = tiles()[cur];
      confirmBox("Удалить навсегда?", "Фото «" + t.dataset.name + "» будет удалено без возможности восстановления.")
        .then(function (ok) {
          if (ok) api("/api/photos/" + t.dataset.id + "/purge").then(function () { afterRemoval(t); toast("Фото удалено"); });
        });
    }
  };

  viewer.addEventListener("click", function (e) {
    var b = e.target.closest("[data-v]");
    if (b && b.dataset.v !== "download") { e.preventDefault(); actions[b.dataset.v](); return; }
    if (e.target.classList.contains("viewer-stage")) close();
  });

  document.addEventListener("keydown", function (e) {
    if (viewer.hidden || dlg.open) return;
    if (e.key === "Escape") close();
    else if (e.key === "ArrowLeft") actions.prev();
    else if (e.key === "ArrowRight") actions.next();
    else if ((e.key === "f" || e.key === "а") && actions.fav && $('[data-v="fav"]', viewer)) actions.fav();
    else if (e.key === "Delete" && $('[data-v="trash"]', viewer)) actions.trash();
  });

  // Свайпы на телефоне
  var sx = null;
  viewer.addEventListener("touchstart", function (e) { sx = e.touches[0].clientX; }, { passive: true });
  viewer.addEventListener("touchend", function (e) {
    if (sx === null) return;
    var dx = e.changedTouches[0].clientX - sx; sx = null;
    if (Math.abs(dx) > 50) (dx < 0 ? actions.next : actions.prev)();
  });
})();
