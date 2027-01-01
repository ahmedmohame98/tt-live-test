const { TikTokLiveConnection, WebcastEvent } = require('tiktok-live-connector');
const roomId = process.argv[2];
const OWNER_UID = '6995960261975819270';
const c = new TikTokLiveConnection('ahmed_m_rg', { processInitialData: false,
  fetchRoomInfoOnConnect: true, enableExtendedGiftInfo: true });
function out(o){ process.stdout.write(JSON.stringify(o) + "\n"); }
function sub(ev, fn){ try { if (ev) c.on(ev, fn); else out({ kind: 'error', msg: 'missing event name' }); } catch (e) { out({ kind: 'error', msg: 'subscribe: ' + String(e.message || e) }); } }

sub(WebcastEvent.CHAT, d => out({ kind: 'chat', user: d.user && d.user.nickname, uid: d.user && d.user.id,
  comment: (d.comment || d.content || (d.common && d.common.content) || ''), keys: Object.keys(d) }));
sub(WebcastEvent.MEMBER, d => out({ kind: 'join', user: d.user && d.user.nickname, uid: d.user && d.user.id, src: 'member' }));
// the library has no VIEWER_COUNT event in 2.6.0 (it is undefined), the real one is ROOM_USER
sub(WebcastEvent.ROOM_USER, d => out({ kind: 'viewers', count: d.total, total: d.totalUser, anon: d.anonymous }));
sub(WebcastEvent.LIVE_INTRO, d => out({ kind: 'raw', ev: 'liveIntro', user: d.user && d.user.nickname, uid: d.user && d.user.id, own: String(d.user && d.user.id) === OWNER_UID }));
// a gift carries who sent it, what it is and what it is worth - read every field the
// message actually has, so the log can price a real gift instead of guessing
sub(WebcastEvent.GIFT, d => {
  const g = d.gift || {}, ext = d.extendedGiftInfo || {};
  out({ kind: 'gift', user: d.user && d.user.nickname, uid: d.user && d.user.id,
    giftId: d.giftId, gift: g.name || ext.name || '', diamonds: g.diamondCount || ext.diamond_count || 0,
    count: d.repeatCount || d.comboCount || 1, repeatEnd: d.repeatEnd ? 1 : 0, groupId: d.groupId || '',
    tray: (d.trayDisplayText && d.trayDisplayText.defaultPattern) || '',
    keys: Object.keys(d).slice(0, 24) });
});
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
    // a room id connects straight to that room; anything else is a unique id and the
    // library resolves the live room itself through its own routes
    if (/^\d{15,}$/.test(String(roomId))) await c.connect(roomId);
    else await c.connect();
    out({ kind: 'status', msg: 'connected', roomId });
    // the room's own gift list: id -> name and diamond price, so a gift id we cannot
    // name from the message still gets its real name and price
    try {
      const list = c.availableGifts;
      if (Array.isArray(list)) {
        const m = {};
        for (const x of list) m[String(x.id)] = { name: x.name || '', diamonds: x.diamond_count || x.diamondCount || 0 };
        out({ kind: 'catalog', n: list.length, gifts: m });
      }
    } catch (e) { out({ kind: 'error', msg: 'catalog: ' + String(e.message || e) }); }
  } catch (e) { out({ kind: 'error', msg: String(e.message || e).slice(0, 200) }); process.exit(1); }
})();
