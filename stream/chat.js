const { TikTokLiveConnection, WebcastEvent } = require('tiktok-live-connector');
const roomId = process.argv[2];
const OWNER_UID = '6995960261975819270';
const c = new TikTokLiveConnection('ahmed_m_rg', { processInitialData: false });
function out(o){ process.stdout.write(JSON.stringify(o) + "\n"); }
function sub(ev, fn){ try { if (ev) c.on(ev, fn); else out({ kind: 'error', msg: 'missing event name' }); } catch (e) { out({ kind: 'error', msg: 'subscribe: ' + String(e.message || e) }); } }

sub(WebcastEvent.CHAT, d => out({ kind: 'chat', user: d.user && d.user.nickname, uid: d.user && d.user.id,
  comment: (d.comment || d.content || (d.common && d.common.content) || ''), keys: Object.keys(d) }));
sub(WebcastEvent.MEMBER, d => out({ kind: 'join', user: d.user && d.user.nickname, uid: d.user && d.user.id, src: 'member' }));
// the library has no VIEWER_COUNT event in 2.6.0 (it is undefined), the real one is ROOM_USER
sub(WebcastEvent.ROOM_USER, d => out({ kind: 'viewers', count: d.total, total: d.totalUser, anon: d.anonymous }));
sub(WebcastEvent.LIVE_INTRO, d => out({ kind: 'raw', ev: 'liveIntro', user: d.user && d.user.nickname, uid: d.user && d.user.id, own: String(d.user && d.user.id) === OWNER_UID }));
sub(WebcastEvent.GIFT, d => out({ kind: 'gift', user: d.user && d.user.nickname, giftId: d.giftId }));
sub(WebcastEvent.LIKE, d => out({ kind: 'like', count: d.likeCount }));
sub(WebcastEvent.SOCIAL, d => out({ kind: 'raw', ev: 'social', action: d.action, user: d.user && d.user.nickname }));
sub(WebcastEvent.FOLLOW, d => out({ kind: 'raw', ev: 'follow', user: d.user && d.user.nickname }));
sub(WebcastEvent.SHARE, d => out({ kind: 'raw', ev: 'share', user: d.user && d.user.nickname }));
sub(WebcastEvent.SUB_NOTIFY, d => out({ kind: 'raw', ev: 'subNotify', user: d.user && d.user.nickname }));
sub(WebcastEvent.CONTROL_MESSAGE, d => out({ kind: 'raw', ev: 'control', action: d.action }));
sub(WebcastEvent.STREAM_END, d => out({ kind: 'raw', ev: 'streamEnd' }));
sub(WebcastEvent.ROOM_MESSAGE, d => out({ kind: 'raw', ev: 'roomMessage' }));
sub(WebcastEvent.BARRAGE, d => out({ kind: 'raw', ev: 'barrage' }));

(async () => {
  try {
    await c.connect(roomId);
    out({ kind: 'status', msg: 'connected', roomId });
  } catch (e) { out({ kind: 'error', msg: String(e.message || e).slice(0, 200) }); process.exit(1); }
})();
