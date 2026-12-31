const { TikTokLiveConnection, WebcastEvent } = require('tiktok-live-connector');
const roomId = process.argv[2];
const c = new TikTokLiveConnection('ahmed_m_rg', { processInitialData: false });
function out(o){ process.stdout.write(JSON.stringify(o) + "\n"); }
(async () => {
  try {
    await c.connect(roomId);
    out({ kind: 'status', msg: 'connected', roomId });
    c.on(WebcastEvent.CHAT, d => out({ kind: 'chat', user: d.user && d.user.nickname, uid: d.user && d.user.id, comment: d.comment }));
    c.on(WebcastEvent.MEMBER, d => out({ kind: 'join', user: d.user && d.user.nickname, uid: d.user && d.user.id }));
    c.on(WebcastEvent.GIFT, d => out({ kind: 'gift', user: d.user && d.user.nickname, giftId: d.giftId }));
    c.on(WebcastEvent.VIEWER_COUNT, d => out({ kind: 'viewers', count: d.viewerCount }));
    c.on(WebcastEvent.LIKE, d => out({ kind: 'like', count: d.likeCount }));
  } catch (e) { out({ kind: 'error', msg: String(e.message || e).slice(0,200) }); process.exit(1); }
})();
