# বাজার দর (Bazar Dor)

বাংলা দৈনিক বাজার দর অ্যাপ — ওয়েব প্রিভিউ + ডেটা পাইপলাইন।

- **ওয়েব অ্যাপ:** https://ohaxy6.github.io/bazar-dor/ (Flutter web build, repo root)
- **ডেটা:** `data/prices.json` — https://ohaxy6.github.io/bazar-dor/data/prices.json
- **ইতিহাস:** `data/history.json` (শেষ ৯০ দিন)
- **উৎস:** কৃষি বিপণন অধিদপ্তর (DAM), market.dam.gov.bd — সারাদেশের গড় খুচরা দর।
  TCB-এর সাইট (tcb.gov.bd) বাইরে থেকে পৌঁছানো যায়নি বলে আপাতত DAM-ই একমাত্র উৎস।

## অটো আপডেট
`.github/workflows/update-prices.yml` প্রতিদিন ১৪:০০ ও ১৯:০০ (ঢাকা) `fetcher/fetch_prices.py`
চালিয়ে DAM থেকে দাম এনে `data/` আপডেট করে কমিট করে।

## অ্যাপ আপডেট করার সময় সতর্কতা
ওয়েব বিল্ড repo root-এ থাকে। নতুন বিল্ড পুশ করার সময় `data/`, `fetcher/`,
`.github/` ফোল্ডার মুছবেন না — শুধু বিল্ড ফাইলগুলো বদলান।
