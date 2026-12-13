"""松绿手册：校园百事通统一前端主题与响应式样式。"""

THEME_CSS = r"""
<style>
:root{
  --cg-paper:#F6F1E6;--cg-card:#FCFAF4;--cg-sidebar:#FBF7EE;
  --cg-ink:#20241F;--cg-soft:#5F6258;--cg-muted:#6F6C60;
  --cg-line:#E4DCCB;--cg-rule:#EDE6D8;--cg-pine:#2E6B4F;
  --cg-pine-tint:#E3EEE6;--cg-red:#B23A2A;--cg-red-tint:#F3E2DB;
  --cg-ochre:#9A6B1E;--cg-ochre-tint:#F6EBD2;--cg-slate:#355C7D;
}
.stApp{background:linear-gradient(180deg,#F8F4EA 0%,#F3EDE1 100%);color:var(--cg-ink);}
.block-container{max-width:1440px;padding:calc(var(--header-height,4rem) + .9rem) 2rem 3rem;}
#MainMenu,footer{visibility:hidden;}
header[data-testid="stHeader"]{background:rgba(246,241,230,.9);backdrop-filter:blur(10px);}
.stApp h1,.stApp h2,.stApp h3,.stApp h4{font-family:"Noto Serif SC","Microsoft YaHei",serif;color:var(--cg-ink);letter-spacing:.01em;}
.stApp p,.stApp li,.stApp label,.stApp button,.stApp input,.stApp textarea{font-family:"Noto Sans SC","Microsoft YaHei",sans-serif;}
.block-container p,.block-container li{line-height:1.78;}
/* 侧栏：纸质目录 */
section[data-testid="stSidebar"]{background:var(--cg-sidebar);border-right:1px solid var(--cg-line);}
section[data-testid="stSidebar"]>div{padding:1.1rem .9rem 1rem;}
section[data-testid="stSidebar"] .cg-brand-row{display:flex;align-items:center;gap:11px;margin:0 4px 19px;}
section[data-testid="stSidebar"] .cg-seal{display:grid;place-items:center;flex:0 0 42px;width:42px;height:42px;border-radius:5px;background:var(--cg-red);color:#FFF8EA;font:600 22px "Noto Serif SC",serif;box-shadow:3px 3px 0 #E7C7B8;}
section[data-testid="stSidebar"] .cg-brand{font:600 20px "Noto Serif SC",serif;line-height:1.2;color:var(--cg-ink);letter-spacing:.02em;}
section[data-testid="stSidebar"] .cg-brand span{display:block;font:500 9px "Noto Sans SC",sans-serif;letter-spacing:1px;color:var(--cg-muted);margin-top:5px;}
section[data-testid="stSidebar"] .stButton>button{background:transparent;border:0;color:var(--cg-soft);text-align:left;justify-content:flex-start;border-radius:4px;font-size:14px;font-weight:500;min-height:42px;padding-left:12px;}
section[data-testid="stSidebar"] .stButton>button:hover{background:#F3E8DE;color:var(--cg-red);}
section[data-testid="stSidebar"] .stButton>button[kind="primary"]{background:#F3E8DE;color:var(--cg-red);border-left:3px solid var(--cg-red);border-radius:4px;font-weight:650;}
section[data-testid="stSidebar"] .stButton>button[kind="primary"]{justify-content:flex-start;text-align:left;}
section[data-testid="stSidebar"] .cg-nav-label{font-size:10px;color:var(--cg-muted);letter-spacing:1.35px;margin:17px 8px 6px;text-transform:uppercase;}
section[data-testid="stSidebar"] [data-testid="stCaptionContainer"]{color:var(--cg-muted);font-size:11px;}
section[data-testid="stSidebar"] .cg-notice{background:transparent;border:0;border-bottom:1px solid var(--cg-rule);border-radius:0;margin:0;padding:7px 4px;}
section[data-testid="stSidebar"] .cg-notice.empty{border:1px dashed var(--cg-line);color:var(--cg-muted);}
/* 页眉与标题 */
.cg-topbar{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid var(--cg-line);padding:0 0 14px;margin-bottom:25px;}
.cg-crumb{font:500 13px "Noto Sans SC",sans-serif;color:var(--cg-muted);}
.cg-crumb b{font:600 15px "Noto Serif SC",serif;color:var(--cg-ink);}
.cg-topbar-status{font:500 11px "Noto Sans SC",sans-serif;color:var(--cg-muted);letter-spacing:.04em;}
.cg-page-kicker{font:600 10px "Noto Sans SC",sans-serif;color:var(--cg-red);letter-spacing:.14em;text-transform:uppercase;margin-bottom:7px;}
.cg-page-title{font:650 34px/1.28 "Noto Serif SC",serif;color:var(--cg-ink);margin:0 0 6px;}
.cg-page-desc{font:400 14px/1.8 "Noto Sans SC",sans-serif;color:var(--cg-soft);max-width:900px;}
.cg-hero{position:relative;overflow:hidden;background:linear-gradient(135deg,#E3EEE6 0%,#F8F4EA 65%,#F3E2DB 100%);color:var(--cg-ink);border:1px solid var(--cg-line);border-radius:7px;padding:35px 38px;margin:4px 0 24px;box-shadow:0 8px 22px rgba(51,48,37,.055);}
.cg-hero:after{content:"";position:absolute;right:-45px;top:-54px;width:205px;height:205px;border-radius:50%;border:18px solid rgba(46,107,79,.12);box-shadow:-32px 42px 0 -12px rgba(178,58,42,.12);pointer-events:none;}
.cg-hero h2{margin:0 0 9px;color:var(--cg-ink);font:650 34px/1.3 "Noto Serif SC",serif;}
.cg-hero p{margin:0;color:var(--cg-soft);max-width:760px;font-size:15px;line-height:1.9;}
.cg-section{font:650 15px "Noto Serif SC",serif;color:var(--cg-ink);margin:19px 0 10px;border-left:3px solid var(--cg-red);padding-left:9px;letter-spacing:.02em;}
/* 通用控件 */
.stApp button[kind="primary"]{background:var(--cg-pine);border-color:var(--cg-pine);color:white;border-radius:5px;font-weight:600;min-height:42px;}
.stApp button[kind="primary"]:hover{background:#245A42;border-color:#245A42;}
.stApp button[kind="secondary"]{background:var(--cg-card);border:1px solid #D2C7B0;color:var(--cg-ink);border-radius:5px;min-height:40px;}
.stApp button:focus-visible{outline:3px solid rgba(46,107,79,.25);outline-offset:2px;}
.stApp [data-baseweb="input"]>div,.stApp [data-baseweb="textarea"]>div,.stApp [data-baseweb="select"]>div{background:var(--cg-card);border-color:#CFC4B0;border-radius:5px;}
.stApp [data-baseweb="input"] input,.stApp [data-baseweb="textarea"] textarea{background:transparent;color:var(--cg-ink);}
.stApp div[data-testid="stVerticalBlockBorderWrapper"]{background:rgba(252,250,244,.9);border-color:var(--cg-line);border-radius:7px;box-shadow:0 5px 16px rgba(51,48,37,.045);}
.stApp div[data-testid="stMetric"]{background:var(--cg-card);border:1px solid var(--cg-line);border-radius:6px;padding:14px 16px;box-shadow:none;}
[data-testid="stDataFrame"]{border:1px solid var(--cg-line);border-radius:6px;overflow:hidden;background:var(--cg-card);}
.stApp [data-testid="stAlert"]{border-radius:5px;}
.cg-badge{font-size:11px;padding:3px 9px;border-radius:4px;border:1px solid;white-space:nowrap;}
.cg-badge.high{color:var(--cg-pine);background:var(--cg-pine-tint);border-color:#C9DED0;}
.cg-badge.medium{color:var(--cg-ochre);background:var(--cg-ochre-tint);border-color:#E5D3A8;}
.cg-badge.low{color:var(--cg-red);background:var(--cg-red-tint);border-color:#E4BDB2;}
.cg-muted{color:var(--cg-muted);font-size:12px;}
.cg-user-msg{max-width:82%;margin:0 0 18px auto;background:var(--cg-card);border:1px solid var(--cg-line);border-left:3px solid var(--cg-pine);border-radius:5px;padding:13px 17px;color:var(--cg-ink);box-shadow:0 3px 10px rgba(51,48,37,.04);}
div[data-testid="stChatMessage"]{background:rgba(252,250,244,.82);border:1px solid var(--cg-line);border-radius:7px;padding:16px 19px;box-shadow:0 5px 16px rgba(51,48,37,.045);}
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
.cg-directory{background:rgba(252,250,244,.75);border:1px solid var(--cg-line);border-radius:6px;padding:15px 19px;margin:10px 0 22px;}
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
.cg-hero-art svg{width:100%;height:auto;display:block;filter:drop-shadow(0 8px 18px rgba(46,107,79,.12));}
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
 .stApp .st-key-mobile-nav{display:block !important;position:fixed;z-index:999;bottom:0;left:0;right:0;padding:.45rem .4rem calc(.45rem + env(safe-area-inset-bottom));background:rgba(251,247,238,.97);border-top:1px solid var(--cg-line);box-shadow:0 -4px 16px rgba(40,38,30,.08);}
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
</style>
"""
