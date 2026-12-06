# shams-ai-org

فريق من 12 وكيل ذكاء اصطناعي (Gemini فقط) بيراقب ويحلل موقع shamsalnil.com، على GitHub كمركز تحكم.
الوكلاء بيحللوا ويقترحوا. مفيش وكيل بينشر على الموقع الحي: أي تغيير جوهري = طلب موافقة + PR يدمجه إنسان.

## الهيكل
- `config/agents.json` تعريف كل وكيل (الدور، الأهداف، الصلاحيات، مين يسلّمله).
- `config/models.json` طبقة الموديلات (fast/smart، retry، fallback، حد يومي).
- `config/guardrails.json` الأفعال الممنوعة والأفعال اللي تحتاج موافقة وkill switch.
- `core/` الكود: store (مهام/ذاكرة/سجلات/مقاييس)، guard، llm، tools، agent.
- `scripts/run_agent.py <id|all|due:daily|due:weekly>`
- `state/` الحالة التشغيلية (مهام، ذاكرة، سجلات، مقاييس، موافقات). مفيش بيانات عملاء ولا أسرار هنا.
- `dashboard/index.html` لوحة التحكم.
- `.github/workflows/` ci, agents (مجدول + يدوي), kill-switch, approve.

## التشغيل
1. Settings > Secrets > Actions: أضف `GEMINI_API_KEY`.
2. Settings > Actions > General: Workflow permissions = Read and write.
3. Actions > Run agents > Run workflow، target مثلا `qa_engineer` أو `all`.
4. افتح `dashboard/index.html` (من الجهاز، أو انشره كصفحة ثابتة)، حط repo وtoken (fine-grained: Contents + Actions على الريبو ده فقط). التوكن بيتحفظ في متصفحك بس.
   ملاحظة: Pages على ريبو خاص محتاجة خطة مدفوعة. اللوحة مفيهاش أسرار، فممكن تتفتح محليًا أو تتنشر من ريبو عام منفصل.

## الأمان والتحكم
- Kill switch: workflow `Kill switch` (on/off) أو متغير `KILL_SWITCH=1` أو ملف `state/KILL_SWITCH`. كل تشغيل بيفحصه الأول.
- أفعال تحتاج موافقة بشرية: publish_site, deploy, delete_data, change_customer_data, change_security_settings, send_bulk_campaign, spend_money, run_server_command.
- الاعتماد: من اللوحة أو workflow `Approve`.
- كل عملية متسجلة في `state/logs/*.jsonl`.
- مفتاح Gemini في GitHub Secrets فقط. CI بيفشل لو لقى شكل مفتاح في الكود.

## الصيانة
- إضافة وكيل: أضفه في `config/agents.json` وأضف collector في `core/agent.py` (EVIDENCE).
- تغيير الموديلات: `config/models.json`.
- الاختبارات: `python -m unittest discover -s tests -v`.
- DeepSeek غير مستخدم (قرار المالك). الخطة كلها مجانية.

## الحالة الحالية (صريحة)
- مختبر: منطق المهام ومنع التكرار والـkill switch والـfallback والتسليم بين الوكلاء (9 اختبارات).
- غير مختبر بعد: نداء Gemini الحقيقي (محتاج المفتاح)، تشغيل الـworkflows على GitHub، أزرار اللوحة على API حقيقي.
- المرحلة التالية: تشغيل أول مرة بعد رفع الريبو وإضافة المفتاح، وبعدها اختبار كل زر.
