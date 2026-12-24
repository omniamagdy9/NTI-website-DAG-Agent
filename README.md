# DAG Coding Agent (NTI training website)

Agent بيقسم الموقع لـ DAG من التاسكات، وبيخترع subagent لكل تاسك، وبيشغّلهم بالتوازي لحد ما الموقع يخلص.

## التشغيل على VS Code (Windows)

افتحي الفولدر من File > Open Folder، وبعدين Terminal > New Terminal:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
```

حطي الـ key بتاع Groq في `.env`، وبعدين:

```powershell
# تجربة من غير key (ردود محفوظة، مفيش LLM)
.venv\Scripts\python main.py --mock --serve

# تشغيل حقيقي
.venv\Scripts\python main.py --serve

# واجهة Streamlit
.venv\Scripts\python -m streamlit run app.py

# لو التشغيل وقف في النص، كمّلي من مكانه
.venv\Scripts\python main.py --resume --serve

# الاختبارات
.venv\Scripts\python -m pytest -q
```

محتاجة Python 3.10 أو أحدث. لو Node.js موجود على الجهاز، الـ agent بيفحص كمان الـ syntax بتاع الـ JavaScript.

## الناتج

- `output/site/`: الموقع النهائي
- `output/plan.json`: الـ DAG والـ subagent specs اللي الـ planner كتبها
- `output/trace.md`: ترتيب التنفيذ والـ subagents (ده الـ trace المطلوب في التاسك)

حسابات الموقع: `student@nti.demo` و `admin@nti.demo`، والباسورد `demo123`.

## تعديل الموقع

كل وصف الصفحات في `coding_agent/site_spec.py`. لو عايزة صفحة جديدة ضيفيها في `PAGES`.
شرح التصميم في `docs/DESIGN.md`.

## النشر على Streamlit Cloud

1. `.venv\Scripts\python publish.py` بينسخ الموقع النهائي لـ `static/site` عشان يترفع مع الكود.
2. ارفعي المشروع على GitHub. ملف `.env` مش هيترفع لأنه في `.gitignore`.
3. من https://share.streamlit.io اختاري Create app، والـ main file هو `app.py`.
4. في Advanced settings > Secrets حطي `GROQ_API_KEY` و `APP_PASSWORD` زي `.streamlit/secrets.toml.example`.

أي حد يقدر يشوف الموقع ويجرب الـ mock. التشغيل الحقيقي محتاج الـ APP_PASSWORD أو key بتاع الزائر.
لتحديث الموقع: شغّلي الـ agent، وبعدين `publish.py`، وبعدين commit و push.
