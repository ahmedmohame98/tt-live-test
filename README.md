# tt-live-test

بث TikTok مباشر مستمر من GitHub Actions.

## إزاي بيشتغل

- `stream/run.sh` بيفتح غرفة جديدة من Streamlabs API في لحظة التشغيل، بيشغّل `stream/live_run.py`
  (مشهد 1080×1920 + شات حقيقي من `tiktok-live-connector` + بنك الكليبات الصوتية) وبيبعت لـ RTMPS.
- كل جوب ٥س٣٠. أول خطوة فيه بتعمل `repository_dispatch` للجوب اللي بعده، والـ concurrency group
  بيخليه يستنى في الطابور لحد ما الجوب الحالي يخلص → السلسلة بتكمل لوحدها.
- `schedule` كل ٦ ساعات شبكة أمان لو السلسلة اتقطعت.
- الـ watchdog جوه `run.sh`: لو الـ runner وقع، بيفتح غرفة جديدة ويكمّل، وبيعمل log للداون تايم.

## Secrets

- `SLOBS_TOKEN` — توكن Streamlabs (بيتعمل منه الغرفة والـ stream key).
- `DISPATCH_TOKEN` — توكن GitHub بصلاحية `repo` عشان self-dispatch.

## ملفات

`stream/clips/` بنك الصوت، `stream/bg.jpg` الخلفية، `stream/fonts/` الخطوط العربية.
