"""松绿手册 · 黄昏校园：校园百事通统一前端主题与响应式样式。

只包含界面表现：本文件不依赖业务模块，也不改动任何接口与功能逻辑。
背景图（侧栏长图、主区底纹、校标）放在同目录 static/ 下，导入时转成 data URI 内嵌，
避免额外引入静态文件服务配置。
素材说明：侧栏与主区底纹取自提供的桂电校园参考图（已裁去角落标记）；
校标为桂林电子科技大学官网公布的白色版本，仅用于本项目界面展示。
管理后台通过 :has() 在纯样式层切换到以湖光山色（图二）为基调的蓝色主题。
"""
from __future__ import annotations

import base64
from pathlib import Path

_STATIC_DIR = Path(__file__).resolve().parent / "static"
_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


def _data_uri(name: str) -> str:
    """把 static/ 下的图片转成 data URI；缺失时返回空串，样式自动退回纯色。"""
    path = _STATIC_DIR / name
    try:
        payload = base64.b64encode(path.read_bytes()).decode("ascii")
    except OSError:
        return ""
    mime = _MIME.get(path.suffix.lower(), "application/octet-stream")
    return f"data:{mime};base64,{payload}"


_CSS = r"""
<style>
:root{
  --cg-paper:#F6EFE1;--cg-card:#FCF8EF;--cg-sidebar:#16291E;
  --cg-ink:#1F2A22;--cg-soft:#4F5B4E;--cg-muted:#7A7361;
  --cg-line:#E3D7C2;--cg-rule:#EEE4D3;--cg-pine:#2C5A43;
  --cg-pine-tint:#E4EEE6;--cg-red:#A9512C;--cg-red-tint:#F4E2D8;
  --cg-ochre:#A6762A;--cg-ochre-tint:#F6EAD2;--cg-slate:#3C5D6B;
  --cg-amber:#C99556;--cg-cream:#FAF3E4;--cg-side-ink:#F3E8D2;
}
.stApp{
  background-color:#F4ECDC;
  background-image:
    radial-gradient(1000px 580px at 88% -8%, rgba(224,154,86,.36) 0%, rgba(224,154,86,0) 62%),
    radial-gradient(900px 600px at 0% 108%, rgba(44,90,67,.20) 0%, rgba(44,90,67,0) 62%),
    linear-gradient(180deg,
      rgba(247,240,228,.95) 0%,
      rgba(247,240,228,.88) 16%,
      rgba(246,238,223,.72) 30%,
      rgba(244,235,218,.52) 44%,
      rgba(243,233,214,.30) 60%,
      rgba(241,230,208,.14) 80%,
      rgba(239,228,204,.04) 100%),
    url("__MAIN_SCENE__"),
    linear-gradient(180deg,#F8F2E6 0%,#F1E7D4 100%);
  background-repeat:no-repeat;
  background-position:center top,center bottom,center,right bottom,center;
  background-size:auto,auto,auto,calc(100vw - 300px) auto,auto;
  background-attachment:scroll,scroll,scroll,fixed,scroll;
  color:var(--cg-ink);
}
.block-container{max-width:1440px;padding:calc(var(--header-height,4rem) + .9rem) 2rem 3rem;}
#MainMenu,footer{visibility:hidden;}
header[data-testid="stHeader"]{background:rgba(246,239,225,.92);border-bottom:1px solid rgba(227,215,194,.55);}
.stApp h1,.stApp h2,.stApp h3,.stApp h4{font-family:"Noto Serif SC","Microsoft YaHei",serif;color:var(--cg-ink);letter-spacing:.01em;}
.stApp p,.stApp li,.stApp label,.stApp button,.stApp input,.stApp textarea{font-family:"Noto Sans SC","Microsoft YaHei",sans-serif;}
.block-container p,.block-container li{line-height:1.78;}
/* 侧栏：夕阳校园照片 + 深松绿过渡，底部以校徽与校训填充 */
section[data-testid="stSidebar"]{
  background-color:#16291E;
  background-image:url("__SIDEBAR_BG__");
  background-size:cover;
  background-position:center top;
  background-repeat:no-repeat;
  border-right:1px solid rgba(201,149,86,.35);
  box-shadow:inset -1px 0 0 rgba(255,255,255,.04);
}
section[data-testid="stSidebar"]>div{padding:1.1rem .9rem 1rem;}
section[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] button{color:var(--cg-side-ink);background:rgba(12,26,19,.38);border:1px solid rgba(243,230,205,.18);border-radius:5px;}
section[data-testid="stSidebar"] .cg-brand-row{
  display:grid;grid-template-columns:auto 1fr;grid-template-areas:"logo logo" "seal brand";
  align-items:center;gap:8px 11px;margin:0 2px 19px;padding:14px 12px 12px;
  border-radius:9px;border:1px solid rgba(246,232,206,.16);
  background:linear-gradient(160deg,rgba(14,28,20,.62),rgba(14,28,20,.26));
  box-shadow:0 6px 18px rgba(0,0,0,.18);
}
section[data-testid="stSidebar"] .cg-brand-row::before{
  content:"";grid-area:logo;width:100%;max-width:250px;height:38px;margin-bottom:2px;
  background:url("__GUET_LOGO__") left center/contain no-repeat;
}
section[data-testid="stSidebar"] .cg-seal{
  grid-area:seal;display:grid;place-items:center;flex:0 0 42px;width:42px;height:42px;
  border-radius:5px;background:linear-gradient(160deg,#C99556,#A9512C);color:#FFF8EA;
  font:600 22px "Noto Serif SC",serif;
  box-shadow:3px 3px 0 rgba(201,149,86,.35),0 4px 10px rgba(0,0,0,.20);
}
section[data-testid="stSidebar"] .cg-brand{grid-area:brand;font:600 20px "Noto Serif SC",serif;line-height:1.2;color:var(--cg-cream);letter-spacing:.02em;text-shadow:0 1px 6px rgba(0,0,0,.35);}
section[data-testid="stSidebar"] .cg-brand span{display:block;font:500 9px "Noto Sans SC",sans-serif;letter-spacing:1px;color:rgba(243,232,212,.72);margin-top:5px;}
section[data-testid="stSidebar"] .stButton>button{
  background:rgba(12,26,19,.38);border:1px solid rgba(243,230,205,.16);color:var(--cg-side-ink);
  text-align:left;justify-content:flex-start;border-radius:6px;font-size:14px;font-weight:500;
  min-height:42px;padding-left:12px;box-shadow:0 2px 8px rgba(0,0,0,.10);
}
section[data-testid="stSidebar"] .stButton>button:hover{background:rgba(201,149,86,.24);border-color:rgba(232,196,139,.55);color:#FFF8EC;}
section[data-testid="stSidebar"] .stButton>button[kind="primary"]{
  background:linear-gradient(100deg,#C99556 0%,#A9602F 100%);
  border-color:rgba(255,228,187,.42);color:#FFF7E8;font-weight:650;
  box-shadow:0 4px 12px rgba(16,24,18,.30);
}
section[data-testid="stSidebar"] .stButton>button[kind="primary"]{justify-content:flex-start;text-align:left;}
section[data-testid="stSidebar"] .cg-nav-label{font-size:10px;color:rgba(240,226,200,.64);letter-spacing:1.6px;margin:17px 8px 6px;text-transform:uppercase;}
section[data-testid="stSidebar"] [data-testid="stCaptionContainer"]{color:rgba(243,232,212,.62);font-size:11px;}
section[data-testid="stSidebar"] .cg-notice{background:transparent;border:0;border-bottom:1px solid rgba(240,226,200,.14);border-radius:0;margin:0;padding:7px 4px;color:var(--cg-side-ink);}
section[data-testid="stSidebar"] .cg-notice.empty{border:1px dashed rgba(240,226,200,.30);color:rgba(243,232,212,.62);}
/* 页眉与标题 */
.cg-topbar{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid var(--cg-line);padding:0 0 14px;margin-bottom:25px;}
.cg-crumb{font:500 13px "Noto Sans SC",sans-serif;color:var(--cg-muted);}
.cg-crumb b{font:600 15px "Noto Serif SC",serif;color:var(--cg-ink);}
.cg-topbar-status{font:500 11px "Noto Sans SC",sans-serif;color:var(--cg-muted);letter-spacing:.04em;}
.cg-page-kicker{font:600 10px "Noto Sans SC",sans-serif;color:var(--cg-red);letter-spacing:.14em;text-transform:uppercase;margin-bottom:7px;}
.cg-page-title{font:650 34px/1.28 "Noto Serif SC",serif;color:var(--cg-ink);margin:0 0 6px;}
.cg-page-desc{font:400 14px/1.8 "Noto Sans SC",sans-serif;color:var(--cg-soft);max-width:900px;}
.cg-hero{position:relative;overflow:hidden;background:linear-gradient(135deg,#F2E3CB 0%,#FAF4E8 60%,#EAD2B4 100%);color:var(--cg-ink);border:1px solid var(--cg-line);border-radius:7px;padding:35px 38px;margin:4px 0 24px;box-shadow:0 8px 22px rgba(51,48,37,.055);}
.cg-hero:after{content:"";position:absolute;right:-45px;top:-54px;width:205px;height:205px;border-radius:50%;border:18px solid rgba(44,90,67,.12);box-shadow:-32px 42px 0 -12px rgba(169,81,44,.12);pointer-events:none;}
.cg-hero h2{margin:0 0 9px;color:var(--cg-ink);font:650 34px/1.3 "Noto Serif SC",serif;}
.cg-hero p{margin:0;color:var(--cg-soft);max-width:760px;font-size:15px;line-height:1.9;}
.cg-section{font:650 15px "Noto Serif SC",serif;color:var(--cg-ink);margin:19px 0 10px;border-left:3px solid var(--cg-red);padding-left:9px;letter-spacing:.02em;}
/* 通用控件 */
.stApp button[kind="primary"]{background:var(--cg-pine);border-color:var(--cg-pine);color:white;border-radius:5px;font-weight:600;min-height:42px;}
.stApp button[kind="primary"]:hover{background:#244D39;border-color:#244D39;}
.stApp button[kind="secondary"]{background:var(--cg-card);border:1px solid #D8C7AC;color:var(--cg-ink);border-radius:5px;min-height:40px;}
.stApp button:focus-visible{outline:3px solid rgba(44,90,67,.25);outline-offset:2px;}
.stApp [data-baseweb="input"]>div,.stApp [data-baseweb="textarea"]>div,.stApp [data-baseweb="select"]>div{background:var(--cg-card);border-color:#D8C7AC;border-radius:5px;}
.stApp [data-baseweb="input"] input,.stApp [data-baseweb="textarea"] textarea{background:transparent;color:var(--cg-ink);}
.stApp div[data-testid="stVerticalBlockBorderWrapper"]{background:rgba(252,248,239,.94);border-color:var(--cg-line);border-radius:7px;box-shadow:0 5px 16px rgba(51,48,37,.05);}
.stApp div[data-testid="stMetric"]{background:var(--cg-card);border:1px solid var(--cg-line);border-radius:6px;padding:14px 16px;box-shadow:none;}
[data-testid="stDataFrame"]{border:1px solid var(--cg-line);border-radius:6px;overflow:hidden;background:var(--cg-card);}
.stApp [data-testid="stAlert"]{border-radius:5px;}
.cg-badge{font-size:11px;padding:3px 9px;border-radius:4px;border:1px solid;white-space:nowrap;}
.cg-badge.high{color:var(--cg-pine);background:var(--cg-pine-tint);border-color:#C9DED0;}
.cg-badge.medium{color:var(--cg-ochre);background:var(--cg-ochre-tint);border-color:#E5D3A8;}
.cg-badge.low{color:var(--cg-red);background:var(--cg-red-tint);border-color:#E4BDB2;}
.cg-muted{color:var(--cg-muted);font-size:12px;}
.cg-user-msg{max-width:82%;margin:0 0 18px auto;background:var(--cg-card);border:1px solid var(--cg-line);border-left:3px solid var(--cg-pine);border-radius:5px;padding:13px 17px;color:var(--cg-ink);box-shadow:0 3px 10px rgba(51,48,37,.04);}
div[data-testid="stChatMessage"]{background:rgba(252,248,239,.92);border:1px solid var(--cg-line);border-radius:7px;padding:16px 19px;box-shadow:0 5px 16px rgba(51,48,37,.05);}
/* 用自绘朱砂印章替代 Streamlit 默认头像，避免重复。 */
div[data-testid="stChatMessage"]>div:first-child:has(>div[data-testid^="stChatMessageAvatar"]){display:none;}
div[data-testid^="stChatMessageAvatar"]{display:none!important;}
.cg-assistant-head{display:flex;align-items:center;gap:10px;margin:2px 0 14px;}
.cg-assistant-seal{display:grid;place-items:center;width:30px;height:30px;background:var(--cg-red);color:#FFF8EA;border-radius:3px;font:600 16px "Noto Serif SC",serif;}
.cg-assistant-name{font:600 15px "Noto Serif SC",serif;color:var(--cg-ink);}
.cg-assistant-sub{font-size:11px;color:var(--cg-muted);}
.cg-source-panel{background:var(--cg-card);border:1px solid var(--cg-line);border-top:3px solid var(--cg-red);border-radius:6px;padding:13px 15px;margin:0 0 15px;}
.cg-source-heading{font:650 17px "Noto Serif SC",serif;color:var(--cg-ink);margin-bottom:5px;}
.cg-source-meta{color:var(--cg-muted);font-size:11px;letter-spacing:.03em;}
.cg-source-block{border-left:2px solid var(--cg-red);padding:6px 0 6px 11px;margin:7px 0;color:var(--cg-soft);font-size:13px;line-height:1.8;}
.cg-matter-intro{font:650 30px/1.34 "Noto Serif SC",serif;color:var(--cg-ink);margin:6px 0 7px;}
.cg-matter-card{border-top:3px solid var(--cg-pine);padding-bottom:2px;}
.cg-matter-number{float:right;color:var(--cg-pine);font:600 20px "Noto Serif SC",serif;}
.cg-matter-title{font:650 22px "Noto Serif SC",serif;color:var(--cg-ink);margin:18px 0 8px;}
.cg-matter-desc{min-height:44px;color:var(--cg-soft);font-size:14px;line-height:1.75;}
.cg-matter-meta{font-size:12px;color:var(--cg-muted);margin:10px 0;}
.cg-directory{background:rgba(252,248,239,.90);border:1px solid var(--cg-line);border-radius:6px;padding:15px 19px;margin:10px 0 22px;}
.cg-directory h3{font:650 19px "Noto Serif SC",serif;color:var(--cg-pine);margin:0 0 7px;}
.cg-directory .intro,.cg-directory .place{color:var(--cg-muted);font-size:13px;}
.cg-directory .entry{padding:14px 0;border-bottom:1px solid var(--cg-rule);}
.cg-directory .copy{color:var(--cg-ink);font-size:14px;line-height:1.8;}
.cg-quick .entry{display:flex;align-items:baseline;gap:18px;}
.cg-quick .identity{flex:0 0 32%;min-width:0;}
.cg-quick .copy{flex:1;min-width:0;}
.cg-life{max-width:900px;margin:0 auto;}
.cg-life h3{border-left:3px solid var(--cg-red);padding-left:10px;color:var(--cg-ink);}
.cg-life .entry{padding:20px 2px;}
.cg-life .identity strong{font:600 17px "Noto Serif SC",serif;}
.cg-life .place{color:var(--cg-pine);margin:5px 0;}
.cg-life .copy{margin-top:7px;line-height:1.9;}
.cg-admin-heading{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;margin:3px 0 21px;}
.cg-admin-title{font:650 32px "Noto Serif SC",serif;color:var(--cg-ink);}
.cg-admin-desc{font-size:13px;color:var(--cg-soft);margin-top:5px;}
.cg-admin-kicker{font-size:10px;color:var(--cg-red);letter-spacing:.14em;text-transform:uppercase;margin-bottom:5px;}
.cg-hero-art svg{width:100%;height:auto;display:block;filter:drop-shadow(0 8px 18px rgba(46,90,67,.12)) sepia(.06) saturate(.96);}
.stApp .st-key-suggest button{justify-content:flex-start;text-align:left;font-weight:500;color:var(--cg-ink);min-height:46px;}
.stApp .st-key-suggest button>div{justify-content:flex-start;text-align:left;}
section[data-testid="stSidebar"] .stButton>button>div{justify-content:flex-start;text-align:left;}
section[data-testid="stSidebar"] .stButton>button p{text-align:left;margin:0;}
/* Mobile navigation is functional; safe-area padding keeps it above the home indicator. */
.stApp .st-key-mobile-nav{display:none !important;}
@media(max-width:900px){
 .block-container{padding:1rem 1rem 5.8rem;}
 .cg-topbar-status{display:none;}
 .cg-hero{padding:27px 22px;margin-bottom:19px;}
 .cg-hero h2{font-size:28px;}
 .cg-user-msg{max-width:94%;}
 .cg-directory{padding:12px 14px;}
 .cg-quick .entry{display:block;}
 .cg-quick .copy{margin-top:5px;}
 .cg-source-panel{margin-top:8px;}
 .block-container [data-testid="stHorizontalBlock"]{gap:10px;}
 .cg-admin-heading{display:block;}
 .cg-admin-title{font-size:28px;}
 .stApp .st-key-mobile-nav{display:block !important;position:fixed;z-index:999;bottom:0;left:0;right:0;padding:.45rem .4rem calc(.45rem + env(safe-area-inset-bottom));background:rgba(247,240,226,.97);border-top:1px solid var(--cg-line);box-shadow:0 -4px 16px rgba(40,38,30,.08);}
 .st-key-mobile-nav [data-testid="stHorizontalBlock"]{display:flex !important;flex-direction:row !important;flex-wrap:nowrap !important;gap:2px !important;}
 .st-key-mobile-nav [data-testid="stColumn"]{flex:1 1 0 !important;width:auto !important;min-width:0 !important;max-width:none !important;}
 .st-key-mobile-nav button{min-height:44px;font-size:11.5px;padding:0 1px;border-radius:4px;white-space:nowrap;}
 .st-key-mobile-nav button[kind="primary"]{background:var(--cg-pine-tint);color:var(--cg-pine);border:1px solid #B9D2C1;}
}
@media(max-width:600px){
 .block-container{padding-left:.8rem;padding-right:.8rem;}
 .cg-page-title,.cg-admin-title{font-size:26px;}
 .cg-section{font-size:14px;}
 .cg-quick .identity{width:100%;}
 .cg-source-heading{font-size:16px;}
 .stApp button{min-height:42px;}
}
/* ===== 管理后台：以图二的湖光山色为基调，整体切换为蓝青湖色 =====
   主界面始终带 mobile-nav 容器，管理后台不带；用 :has 做纯样式分支，不改 app.py。 */
.stApp:not(:has(.st-key-mobile-nav)){
  --cg-paper:#EAF3F7;--cg-card:#F8FCFE;--cg-sidebar:#0E2A39;
  --cg-ink:#12313E;--cg-soft:#365564;--cg-muted:#6C8794;
  --cg-line:#CFE1E9;--cg-rule:#DEECF2;--cg-pine:#236A87;
  --cg-pine-tint:#D9ECF4;--cg-red:#2D7FA8;--cg-red-tint:#DCEFF7;
  --cg-ochre:#4A7E64;--cg-ochre-tint:#E2EFE8;--cg-slate:#3A6B82;
  --cg-amber:#73B0CD;--cg-cream:#F2FAFD;--cg-side-ink:#EAF5FA;
  background-color:var(--cg-paper);
  background-image:
    radial-gradient(1100px 620px at 88% -8%, rgba(108,176,208,.36) 0%, rgba(108,176,208,0) 62%),
    radial-gradient(860px 560px at -8% 108%, rgba(46,107,85,.16) 0%, rgba(46,107,85,0) 62%),
    linear-gradient(180deg,
      rgba(237,247,251,.95) 0%,
      rgba(234,245,250,.90) 16%,
      rgba(229,242,249,.70) 30%,
      rgba(224,239,247,.48) 46%,
      rgba(222,237,246,.28) 64%,
      rgba(220,236,245,.14) 84%,
      rgba(218,234,244,.05) 100%),
    url("__ADMIN_SCENE__"),
    linear-gradient(180deg,#F2F9FC 0%,#E3EFF5 100%);
  background-repeat:no-repeat;
  background-position:center top,center bottom,center,right bottom,center;
  background-size:auto,auto,auto,calc(100vw - 300px) auto,auto;
  background-attachment:scroll,scroll,scroll,fixed,scroll;
  color:var(--cg-ink);
}
.stApp:not(:has(.st-key-mobile-nav)) header[data-testid="stHeader"]{background:rgba(232,244,249,.84);border-bottom-color:rgba(202,226,236,.62);}
.stApp:not(:has(.st-key-mobile-nav)) section[data-testid="stSidebar"]{
  background-color:#0E2A39;
  background-image:url("__ADMIN_SIDEBAR__");
  background-size:cover;
  background-position:center top;
  background-repeat:no-repeat;
  border-right:1px solid rgba(124,188,214,.35);
  box-shadow:inset -1px 0 0 rgba(255,255,255,.04);
}
.stApp:not(:has(.st-key-mobile-nav)) section[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] button{color:var(--cg-side-ink);background:rgba(8,24,33,.42);border:1px solid rgba(214,238,250,.18);border-radius:5px;}
.stApp:not(:has(.st-key-mobile-nav)) section[data-testid="stSidebar"] .cg-brand-row{
  border-color:rgba(214,238,250,.18);
  background:linear-gradient(160deg,rgba(8,26,37,.64),rgba(8,26,37,.28));
  box-shadow:0 6px 18px rgba(0,0,0,.18);
}
.stApp:not(:has(.st-key-mobile-nav)) section[data-testid="stSidebar"] .cg-seal{
  background:linear-gradient(160deg,#6BAED0,#1F607D);
  box-shadow:3px 3px 0 rgba(91,163,196,.35),0 4px 10px rgba(0,0,0,.20);
}
.stApp:not(:has(.st-key-mobile-nav)) section[data-testid="stSidebar"] .cg-brand{color:#F2FAFD;}
.stApp:not(:has(.st-key-mobile-nav)) section[data-testid="stSidebar"] .cg-brand span{color:rgba(222,241,250,.72);}
.stApp:not(:has(.st-key-mobile-nav)) section[data-testid="stSidebar"] .stButton>button{
  background:rgba(8,24,33,.42);border:1px solid rgba(214,238,250,.16);color:#E8F4FA;
  box-shadow:0 2px 8px rgba(0,0,0,.10);
}
.stApp:not(:has(.st-key-mobile-nav)) section[data-testid="stSidebar"] .stButton>button:hover{
  background:rgba(107,174,208,.25);border-color:rgba(170,219,240,.55);color:#F6FCFF;
}
.stApp:not(:has(.st-key-mobile-nav)) section[data-testid="stSidebar"] .stButton>button[kind="primary"]{
  background:linear-gradient(100deg,#5AA8CC 0%,#1F607D 100%);
  border-color:rgba(214,238,250,.42);color:#F6FCFF;
  box-shadow:0 4px 12px rgba(8,24,33,.30);
}
.stApp:not(:has(.st-key-mobile-nav)) section[data-testid="stSidebar"] .cg-nav-label{color:rgba(214,238,250,.64);}
.stApp:not(:has(.st-key-mobile-nav)) section[data-testid="stSidebar"] [data-testid="stCaptionContainer"]{color:rgba(224,242,250,.62);}
.stApp:not(:has(.st-key-mobile-nav)) section[data-testid="stSidebar"] .cg-notice{border-bottom-color:rgba(214,238,250,.14);color:var(--cg-side-ink);}
.stApp:not(:has(.st-key-mobile-nav)) section[data-testid="stSidebar"] .cg-notice.empty{border-color:rgba(214,238,250,.30);color:rgba(224,242,250,.62);}
.stApp:not(:has(.st-key-mobile-nav)) button[kind="primary"]:hover{background:#184C63;border-color:#184C63;}
.stApp:not(:has(.st-key-mobile-nav)) button[kind="secondary"]{border-color:#B9D5E1;}
.stApp:not(:has(.st-key-mobile-nav)) button:focus-visible{outline-color:rgba(45,127,168,.28);}
.stApp:not(:has(.st-key-mobile-nav)) [data-baseweb="input"]>div,
.stApp:not(:has(.st-key-mobile-nav)) [data-baseweb="textarea"]>div,
.stApp:not(:has(.st-key-mobile-nav)) [data-baseweb="select"]>div{border-color:#B9D5E1;}
.stApp:not(:has(.st-key-mobile-nav)) div[data-testid="stVerticalBlockBorderWrapper"]{
  background:rgba(248,252,254,.95);box-shadow:0 5px 16px rgba(31,72,90,.08);
}
.stApp:not(:has(.st-key-mobile-nav)) [data-testid="stJson"] .react-json-view{background-color:rgba(244,250,253,.95)!important;border-radius:5px;}
.stApp:not(:has(.st-key-mobile-nav)) [data-testid="stCode"] pre{background:rgba(240,248,252,.96)!important;border-radius:5px;}
.stApp:not(:has(.st-key-mobile-nav)) .cg-hero-art svg{filter:drop-shadow(0 8px 18px rgba(31,96,125,.14)) saturate(.94) hue-rotate(-6deg);}
@media(max-width:900px){
 .stApp{background-size:auto,auto,auto,100vw auto,auto;background-position:center top,center bottom,center,center bottom,center;}
 .stApp:not(:has(.st-key-mobile-nav)){background-size:auto,auto,auto,100vw auto,auto;background-position:center top,center bottom,center,center bottom,center;}
}
</style>
"""

THEME_CSS = (
    _CSS.replace("__SIDEBAR_BG__", _data_uri("sidebar-bg.jpg"))
    .replace("__MAIN_SCENE__", _data_uri("main-scene.webp"))
    .replace("__GUET_LOGO__", _data_uri("guet-logo-white.png"))
    .replace("__ADMIN_SCENE__", _data_uri("admin-scene.webp"))
    .replace("__ADMIN_SIDEBAR__", _data_uri("sidebar-bg-admin.jpg"))
)
