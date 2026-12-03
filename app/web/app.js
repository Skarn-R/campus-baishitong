/* 校园百事通 · 前端逻辑（无框架、无依赖） */
(function () {
  var $ = function (s) { return document.querySelector(s); };
  var state = { busy: false, thread: [] };
  var NAMES = { chat: "对话", matters: "办事大厅", kb: "知识库", stats: "运行状态" };

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function el(html) {
    var d = document.createElement("div");
    d.innerHTML = html.trim();
    return d.firstChild;
  }

  /* ---------------- 路由 ---------------- */
  function go(v) {
    document.querySelectorAll(".view").forEach(function (s) { s.classList.remove("on"); });
    var target = $("#v-" + v);
    if (target) target.classList.add("on");
    document.querySelectorAll(".nav a").forEach(function (a) {
      a.classList.toggle("on", a.dataset.v === v);
    });
    $("#crumb").textContent = NAMES[v] || "";
    if (v === "kb") loadDocs();
    if (v === "stats") loadStats();
    if (v === "matters") loadMatters();
  }
  document.querySelectorAll(".nav a").forEach(function (a) {
    a.addEventListener("click", function () { go(a.dataset.v); });
  });

  /* ---------------- 出处抽屉 ---------------- */
  function openCite(c) {
    $("#d-title").textContent = "《" + c.doc_title + "》";
    var loc = c.page ? "第 " + c.page + " 页" : (c.section || "原文");
    $("#d-meta").textContent = (c.section ? c.section + " · " : "") + loc + " · " + (c.source || "");
    $("#d-quote").textContent = c.snippet || "";
    $("#drawer").classList.add("open");
  }
  $("#d-close").addEventListener("click", function () {
    $("#drawer").classList.remove("open");
  });

  /* ---------------- 渲染 ---------------- */
  function bubbleUser(text) {
    return el('<div class="msg user"><div class="ava u">我</div><div class="bubble"><p>' + esc(text) + "</p></div></div>");
  }
  function bubbleLoading() {
    return el('<div class="msg"><div class="ava a">智</div><div class="bubble">' +
      '<div class="typing"><i></i><i></i><i></i><span style="margin-left:6px">正在检索学校文件…</span></div></div></div>');
  }

  function renderAnswer(r) {
    var confMap = { high: ["依据充分", "hi"], medium: ["依据部分", "mid"], low: ["没有把握", "low"] };
    var conf = confMap[r.confidence.level] || confMap.medium;
    var html = '<div class="meta"><span class="badge ' + conf[1] + '">' + conf[0] + "</span>";
    html += "<span>" + esc(r.mode === "refuse" ? "未找到依据" : (r.matter ? "办事 · " + r.matter.name : "知识问答")) + "</span>";
    html += '<span style="color:#9aabbd">· ' + (r.latency_ms < 1000 ? r.latency_ms + " ms" : (r.latency_ms / 1000).toFixed(1) + " s") + "</span></div>";

    html += '<div class="ans">' + r.answer.split("\n").map(function (p) {
      return p.trim() ? "<p>" + decorate(p) + "</p>" : "";
    }).join("") + "</div>";

    if (r.citations && r.citations.length) {
      html += '<div class="sect-t">出处</div><div class="srcs">';
      r.citations.forEach(function (c) {
        html += '<span class="src" data-idx="' + c.idx + '"><b>' + c.idx + "</b> " +
          esc(c.doc_title) + (c.page ? " · 第 " + c.page + " 页" : (c.section && c.section.indexOf(c.doc_title) < 0 ? " · " + esc(c.section) : " · 原文")) + "</span>";
      });
      html += "</div>";
    }
    if (r.checklist && r.checklist.length) {
      html += '<div class="sect-t">材料清单（点击可勾选）</div><div class="chips">';
      r.checklist.forEach(function (it) {
        html += '<span class="chip" title="' + esc(it.where) + '">' + esc(it.item) + "</span>";
      });
      html += "</div>";
    }
    if (r.matter && r.matter.steps && r.matter.steps.length) {
      html += '<div class="sect-t">办理步骤</div><div class="muted">';
      r.matter.steps.forEach(function (s, i) { html += (i + 1) + ". " + esc(s) + " "; });
      html += "</div>";
      html += '<div class="muted" style="margin-top:6px">' + esc(r.matter.office || "") +
        (r.matter.phone ? " · " + esc(r.matter.phone) : "") +
        (r.matter.deadline ? "　⏱ " + esc(r.matter.deadline) : "") + "</div>";
    }
    if (r.problems && r.problems.length) {
      html += '<div class="problems">' + r.problems.slice(0, 3).map(function (p) {
        return "<div>· " + esc(p.reason) + "：" + esc(p.sentence) + "…</div>";
      }).join("") + "</div>";
    }
    var wrap = el('<div class="msg"><div class="ava a">智</div><div class="bubble">' + html + "</div></div>");
    var citeMap = {};
    (r.citations || []).forEach(function (c) { citeMap[c.idx] = c; });
    wrap.querySelectorAll(".src").forEach(function (s) {
      s.addEventListener("click", function () { openCite(citeMap[s.dataset.idx]); });
    });
    wrap.querySelectorAll(".chip").forEach(function (c) {
      c.addEventListener("click", function () { c.classList.toggle("done"); });
    });
    return wrap;
  }

  // 把回答里的 [1] 变成可点的小方块
  function decorate(text) {
    var out = esc(text);
    out = out.replace(/\[(\d+)\]/g, function (m, n) {
      return '<span class="cite" data-idx="' + n + '">' + n + "</span>";
    });
    return out;
  }

  /* ---------------- 提问 ---------------- */
  function ask(q) {
    if (state.busy || !q.trim()) return;
    state.busy = true;
    $("#sugg").style.display = "none";
    var thread = $("#thread");
    thread.appendChild(bubbleUser(q));
    var loading = bubbleLoading();
    thread.appendChild(loading);
    window.scrollTo(0, document.body.scrollHeight);

    fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: q })
    }).then(function (r) { return r.json(); }).then(function (r) {
      loading.remove();
      if (!r.ok) {
        thread.appendChild(el('<div class="msg"><div class="ava a">智</div><div class="bubble"><div class="err">' +
          esc(r.error || "出错了") + "</div></div></div>"));
      } else {
        var node = renderAnswer(r);
        thread.appendChild(node);
        node.querySelectorAll(".cite").forEach(function (c) {
          c.addEventListener("click", function () {
            var cite = (r.citations || []).find(function (x) { return String(x.idx) === c.dataset.idx; });
            if (cite) openCite(cite);
          });
        });
      }
      window.scrollTo(0, document.body.scrollHeight);
    }).catch(function (e) {
      loading.remove();
      thread.appendChild(el('<div class="msg"><div class="ava a">智</div><div class="bubble"><div class="err">请求失败：' +
        esc(e.message) + "（服务是不是没启动？）</div></div></div>"));
    }).then(function () {
      state.busy = false;
    });
  }

  $("#send").addEventListener("click", function () {
    var q = $("#input").value;
    $("#input").value = "";
    ask(q);
  });
  $("#input").addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      $("#send").click();
    }
  });
  $("#newchat").addEventListener("click", function () {
    $("#thread").innerHTML = "";
    $("#sugg").style.display = "";
    go("chat");
  });

  /* ---------------- 示例问题 ---------------- */
  var SUGG = [
    ["我要报销", "差旅、材料、流程"],
    ["校园卡丢了", "补办流程与地点"],
    ["评奖学金", "条件、材料、时间"],
    ["缓考怎么申请", "条件与截止时间"],
    ["找不到地方", "楼栋、窗口、电话"],
    ["看一张通知", "拍照提问（待接入）"]
  ];
  var row = $("#sugg-row");
  SUGG.forEach(function (s) {
    var d = el('<div class="card2"><b>' + s[0] + "</b>" + s[1] + "</div>");
    d.addEventListener("click", function () { ask(s[0] + "，怎么办？"); });
    row.appendChild(d);
  });

  /* ---------------- 知识库 ---------------- */
  function loadDocs() {
    fetch("/api/docs").then(function (r) { return r.json(); }).then(function (meta) {
      var docs = meta.docs || [];
      $("#kb-sub").textContent = "共 " + docs.length + " 份文档，" + (meta.chunks || 0) + " 个块；" +
        (meta.built_at ? "最近入库 " + meta.built_at : "尚未入库");
      var tb = $("#kb-table tbody");
      tb.innerHTML = "";
      docs.forEach(function (d) {
        tb.appendChild(el("<tr><td><b>" + esc(d.title) + "</b></td><td>" + esc(d.file) +
          "</td><td>" + d.chars + "</td><td>" + d.chunks + "</td></tr>"));
      });
      if (!docs.length) {
        tb.appendChild(el('<tr><td colspan="4" class="muted">还没有文档。把文件放进 app/data/raw，或在上方上传。</td></tr>'));
      }
      if (meta.errors && meta.errors.length) {
        tb.appendChild(el('<tr><td colspan="4" class="muted">有 ' + meta.errors.length +
          " 个文件未能入库：" + esc(meta.errors.map(function (e) { return e.file; }).join("、")) + "</td></tr>"));
      }
      $("#tag-chunks").textContent = "知识库 " + (meta.chunks || 0) + " 块";
    });
  }

  $("#upload").addEventListener("click", function () {
    var f = $("#file").files[0];
    if (!f) { $("#up-state").textContent = "先选一个文件"; return; }
    $("#up-state").textContent = "上传中…";
    fetch("/api/upload?name=" + encodeURIComponent(f.name), { method: "POST", body: f })
      .then(function (r) { return r.json(); })
      .then(function (r) {
        $("#up-state").textContent = r.ok ? "已入库，共 " + r.meta.chunks + " 块" : ("失败：" + r.error);
        loadDocs();
        refreshTags();
      }).catch(function (e) { $("#up-state").textContent = "失败：" + e.message; });
  });

  /* ---------------- 状态 ---------------- */
  function loadStats() {
    fetch("/api/stats").then(function (r) { return r.json(); }).then(function (s) {
      var kp = [
        [s.docs || 0, "文档数", ""],
        [s.chunks || 0, "知识块", ""],
        [s.avg_latency_ms ? s.avg_latency_ms + " ms" : "—", "平均响应", "最近 50 次"],
        [s.llm ? "已接入" : "未接入", "DeepSeek", s.llm ? s.model : "当前为抽取式回答"]
      ];
      $("#kpis").innerHTML = kp.map(function (k) {
        return '<div class="kpi"><div class="n">' + k[0] + '</div><div class="l">' + k[1] +
          "</div><div class=\"d\">" + esc(k[2]) + "</div></div>";
      }).join("");
      var tb = $("#recent tbody");
      tb.innerHTML = "";
      (s.recent || []).slice().reverse().forEach(function (x) {
        tb.appendChild(el("<tr><td>" + esc(x.q) + "</td><td>" + x.ms + " ms</td><td>" + esc(x.conf) + "</td></tr>"));
      });
      if (!(s.recent || []).length) {
        tb.appendChild(el('<tr><td colspan="3" class="muted">还没有提问记录</td></tr>'));
      }
    });
  }

  /* ---------------- 办事大厅 ---------------- */
  function loadMatters() {
    fetch("/api/matters").then(function (r) { return r.json(); }).then(function (d) {
      var box = $("#matters");
      box.innerHTML = "";
      (d.matters || []).forEach(function (m) {
        var html = '<div class="card"><h3>' + esc(m.name) + '</h3><div class="sub">' +
          esc((m.steps || []).length) + " 步 · " + esc(m.office || "") + "</div>";
        (m.materials || []).forEach(function (it) {
          html += '<div class="mat"><div class="box"></div><div><div class="t">' + esc(it.item) +
            '</div><div class="w">' + esc(it.where) + "</div></div></div>";
        });
        html += '<div class="muted" style="margin-top:10px">截止：' + esc(m.deadline || "—") +
          "　电话：" + esc(m.phone || "—") + "</div>";
        html += '<div style="margin-top:12px"><button class="btn" data-q="' +
          esc(m.name + "怎么办？") + '">问一问</button></div></div>';
        var node = el(html);
        node.querySelectorAll(".mat").forEach(function (x) {
          x.addEventListener("click", function () { x.classList.toggle("on"); });
        });
        node.querySelector(".btn").addEventListener("click", function () {
          go("chat");
          ask(this.dataset.q);
        });
        box.appendChild(node);
      });
    });
  }

  /* ---------------- 启动 ---------------- */
  function refreshTags() {
    fetch("/api/stats").then(function (r) { return r.json(); }).then(function (s) {
      $("#llm-state").textContent = s.llm ? "DeepSeek 已接入" : "未接入大模型";
      $("#tag-mode").textContent = s.llm ? "模型 " + s.model : "抽取模式";
      $("#tag-chunks").textContent = "知识库 " + (s.chunks || 0) + " 块";
    });
  }
  refreshTags();
  loadDocs();

  // 支持用链接直接提问：http://127.0.0.1:8000/?q=校园卡丢了去哪补
  var q0 = new URLSearchParams(location.search).get("q");
  if (q0) setTimeout(function () { ask(q0); }, 200);
})();

