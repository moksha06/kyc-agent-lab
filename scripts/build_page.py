t = open("web/template.html").read()
for k, f in (("__HARNESS__", "output/harness.json"), ("__SCREENING__", "output/screening_eval.json"), ("__CASES__", "data/synthetic/cases.json")):
    t = t.replace(k, open(f).read())
open("output/kyc_lab.html", "w").write(t); print("Wrote output/kyc_lab.html")
