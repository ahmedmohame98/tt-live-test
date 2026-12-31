# HANDOFF — البث المباشر على تيك توك (tt-live-test)

آخر تحديث: 2027-01-01 00:50 (Africa/Cairo). الكاتب: الـtask agent السابق (بينتهي 03:00).

## 1) الحالة دلوقتي

| حاجة | القيمة |
|---|---|
| الحساب | @ahmed_m_rg (tiktok) — 1978 متابع، 9492 لايك |
| البث | **شغال** (live) |
| الغرفة الحالية | `2138324717584515176` |
| الجوب الشغال | run `53034980580` (in_progress، بدأ 2026-12-31 22:40 EET، بينتهي ~04:05) |
| الجوب اللي بعده | بيتعمل dispatch تلقائي قبل نهاية الجوب بـ600 ثانية (nextrun.py) |
| آخر كوميت على main | `5096388` (بنك القصص m01–m12 + دورة جديدة) |
| الريبو | https://github.com/ahmedmohame98/tt-live-test (public، branch main) |
| status.json | https://raw.githubusercontent.com/ahmedmohame98/tt-live-test/main/status.json |

أرقام آخر قراءة (00:20 EET): تعليقات 0، هدايا 0، joins 0، مشاهدين متزامنين 0–1، clips 316.

## 2) إزاي البث شغال (البنية)

- **GitHub Actions** هو المشغّل الوحيد (السيرفر المحلي بينام). Workflow: `.github/workflows/live.yml` — الاسم `tiktok-live`، `runs-on: ubuntu-24.04` (مش latest: مفيش pygame wheel)، Python 3.12، `timeout-minutes: 355`.
- **الـtriggers**: `repository_dispatch` (type `chain`)، `schedule: */5 * * * *` (شبكة أمان لو السلسلة اتقطعت)، `workflow_dispatch` (يدوي).
- **السلسلة**: كل جوب بيبث `seconds` (افتراضي 19500 = 5س 25د). قبل النهاية بـ10 دقايق `nextrun.py` بيعمل dispatch للجوب اللي بعده بـ`warm=1, wait_for=<run_id الحالي>`.
- **الحماية من التزاحم**: `concurrency: group=live` (الجوبات الـwarm في group لوحدها) + خطوة `guard` (`wait_turn.py`) بتستنى الجوب السابق يخلص لحد 1200 ث، وبعدها تبث. أي جوب `schedule` بيتخطى لو فيه جوب شغال.
- **prewarm**: خطوة قبل الـguard بتستورد `live_run` (pygame + الخطوط + الكليبس) عشان البث يبدأ في ~1 ثانية. الفجوة بين غرفة وغرفة اتقاست: 40–43 ثانية (قبل prewarm كانت 74–86).
- **الغرفة والمفتاح**: `newroom.py` بياخد room+stream key جديد من Streamlabs API لكل دورة (المفتاح `stream-<roomId>?...&expire=7d`). التوكن `secrets.SLOBS_TOKEN`.
- **داخل الجوب**: `run.sh` supervisor — loop: غرفة جديدة → `live_run.py` يبث لحد الـdeadline → `endroom.py` يقفل الغرفة → تكرار. ده الـauto-rescue الوحيد المسموح (لو البث مات فعلاً). بيسجّل في `stream/logs/supervisor.log` و`status.json` على main كل دقيقة (`heartbeat.py`).

## 3) إزاي تعرف إن البث واقع

1. `status.json` → لو `updated` أقدم من 5 دقايق = العملية ماتت. `supervisor_tail` بيقول آخر سطور اللوج.
2. GitHub API: `GET /repos/ahmedmohame98/tt-live-test/actions/runs?per_page=3` → مفيش `in_progress` = مفيش بث.
3. تأكيد من تيك توك نفسه: `yt-dlp -f flv-hd -g "https://www.tiktok.com/@ahmed_m_rg/live"` → لو رجّع URL فيه `stream-<roomId>` يبقى live، ولو فاضي/خطأ يبقى مش live. (متستخدمش `api-live/user/room` — بيرجّع فاضي وبيريت-ليميت.)

## 4) إزاي ترجعه

- **لو مفيش جوب شغال**: dispatch:
  `POST https://api.github.com/repos/ahmedmohame98/tt-live-test/dispatches` body `{"event_type":"chain","client_payload":{"seconds":"19800"}}` بـ`Authorization: Bearer <token>`.
- **لو فيه جوب شغال بس البث مقطوع**: استنى الـsupervisor (بيلف غرفة جديدة لوحده)، أو لو الجوب نفسه عالق: `POST /actions/runs/<id>/cancel` وبعدين dispatch.
- **التوكن**: جوه Actions اسمه `secrets.DISPATCH_TOKEN`. من بره: التوكن الكلاسيكي مدفون في git remote URL للكلون:
  `TOK=$(cd /workspace/ghrepo && git remote get-url origin | sed 's#.*x-access-token:\([^@]*\)@.*#\1#')`
  (الملف القديم `/home/sandbox/.vault/github-classic-token-tt-live-7e99c8/password` **مش موجود** بعد إعادة بناء البيئة — استخدم الـremote.)
- بعد أي تعديل: `cd /workspace/ghrepo && git add -A && git commit -m "..." && git push origin main`. الجوب الشغال **مش** بياخد التعديل؛ التعديل بيدخل مع أول جوب جديد. **استبدال الجوب المنتظر (اللي لسه ما بدأش) مسموح** — ولو عملته لازم يتقال في التقرير.

## 5) البنك الحالي (239 كليب wav، 44.1kHz مونو)

| المجموعة | الـid | العدد | ملاحظات |
|---|---|---|---|
| هوكس | h01–h20 | 18 | **h05 و h17 ناقصين** |
| قصص غموض | m01–m12 | 12 | العمود الفقري الجديد، 68–83 ث للقصة |
| قصص قديمة | s02–s18 + n01–n04 | 20 | s01 مش موجود |
| أسئلة تفاعل | q01–q60 | 60 | |
| أسطر فاصلة | fl01–fl32 + f02–f12 | 43 | |
| CTA | cta01–cta24 (متفرقة) + l01,l03,l05 | 21 | |
| ردود على أحداث | g01–g30، as01–08، co01–08، jo01–07، wh01–06، ge01–06 | 71 | بتشتغل بس لما يجي join/comment/gift/like حقيقي |
| مشاهير | fa01–fa40 | 0 | النصوص موجودة في `content/famous_v1.json` ومفيش صوت |

**الدورة** (`stream/live_run.py`): `CYCLE = ["hook","story","neutral","question","story","neutral"]` — يعني هوك → قصة كاملة → سطر فاصل → سؤال → قصة → سطر فاصل. `CTA_EVERY=240` ث. كل رابعة `story` بتاخد قصة من `story_old` عشان الـ12 ميفضلوش يلفوا على نفسهم.
ترتيب القصص مقصود (مفيش نوعين متشابهين ورا بعض): `m01 m03 m06 m09 m05 m12 m02 m04 m10 m08 m07 m11`.

**محتوى القصص** (نصوص/سكربتات) في `content/`: `mystery_v1..v4.json` (160 قصة)، `hooks_v1.json`، `questions_v1.json`، `famous_v1.json`.

## 6) قواعد ثابتة من صاحب الحساب (متتخالفش)

- **ممنوع أي restart للبث من غير إذنه.** الاستثناء الوحيد: الـsupervisor لو البث مات فعلاً، وبعدها يتقال السبب.
- ممنوع موسيقى في الخلفية.
- ممنوع أرقام أو أسماء مشاهير مخترعة، ممنوع أسماء/أعداد مشاهدين وهمية، ممنوع طلب هدايا/لايك/شير.
- مفيش حاجة على الشاشة مش حقيقية (chat box وبابل الرد بس لما ييجي تعليق حقيقي). لوحة إكس/أو مقفولة (`XO_BOARD=0`).
- مفيش نشر من غير كلمته، ومفيش فلوس.
- الأسلوب في التقارير: أرقام، قصير، بدون مبالغة.

## 7) مفتوح / الخطوة اللي بعدها

1. **قصص ناقصة**: 12 من 160. محتاج 40–60 قصة عشان ساعة من غير تكرار ملحوظ. صاحب الحساب بيبعت دفعات (m01–m12 وصلوا 2026-12-31/2027-01-01). الـpipeline: يستقبل zip + manifest tsv، يتأكد بالنسخ الصوتي، يحوّل 24k→44.1k مونو، يظبط الصوت على ~−20 dB، يحطهم في `stream/clips/` بنفس الـid، كوميت + push.
2. **هوكس ناقصة**: h05، h17.
3. **مجموعة المشاهير**: نصوص جاهزة، محتاجة صوت (fa01–fa40).
4. **أرقام اللايف**: TikTok Studio على الويب **مفيهوش** قسم LIVE لحسابك (كل المسارات 404). أرقام اللايف (unique viewers، average watch time، gifters، diamonds) في **LIVE Center** جوه تطبيق تيك توك أو LIVE Studio ديسكتوب. المطلوب من صاحب الحساب: سكرين شوت.
5. **أرقام الفيديو** (Studio → Posts، 00:47 EET): الفيديو المنشور `7725406232244276500` («بث طول اليوم: قصص غموض…») = **60 مشاهدة، 1 لايك، 0 تعليق، 0 شير**، privacy Everyone. باقي الحساب 46 بوست، معظمهم «Only me»؛ أعلى فيديو (Lamborghini) 1302 مشاهدة / 55 لايك، وفيديوهات القرآن 1066–1336 مشاهدة / 49–479 لايك (بس مقفولة على «Only me» دلوقتي).
   - **متوسط مدة المشاهدة مش متاح على Studio الويب** — تيك توك بيظهره في التطبيق بس، والفيديو لسه تحت عتبة تحليل الفيديو (التاب بيقول «No top posts»).
   - **المتابعين** (Analytics → Followers): إجمالي 2K، وصافي آخر 7 أيام **−3** (خسارة صافية). أعمار المتابعين: 25–34 = 45.8%، مصر 11.3%، فرنسا/إيطاليا 5.3%.
6. **المشكلة الأساسية**: البث 111 دقيقة بـ0 مشاهد و0 هدايا. يعني الفلوس مش جاية من اللايف دلوقتي. الإصلاح المطلوب: محتوى أقوى + هوك أقوى + نشر فيديوهات تجيب ناس للايف.
