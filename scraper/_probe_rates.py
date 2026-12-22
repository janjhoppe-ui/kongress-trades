import requests
UA={"User-Agent":"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15","Accept":"*/*"}
for u in ["https://markets.newyorkfed.org/api/rates/unsecured/effr/last/3.json",
          "https://api.statistiken.bundesbank.de/rest/data/BBK01/SU0202?format=csv&lang=en&lastNObservations=3",
          "https://api.statistiken.bundesbank.de/rest/data/BBK01/SU0200?format=csv&lang=en&lastNObservations=3",
          "https://api.statistiken.bundesbank.de/rest/data/BBIN1/D.I0.EUR.ECBDFR.EUR.ME.N?format=csv&lang=en&lastNObservations=3",
          "https://www.bundesbank.de/statistic-rmi/StatisticDownload?tsId=BBK01.SU0202&its_csvFormat=en&its_fileFormat=csv&mode=its&its_from=2026-11",
          "https://data-api.ecb.europa.eu/service/data/FM/D.U2.EUR.4F.KR.DFR.LEV?format=csvdata&lastNObservations=2"]:
    try:
        r=requests.get(u,headers=UA,timeout=15); print("PROBE",r.status_code,u[:70],r.text[:400].replace("\n"," | "))
    except Exception as e: print("PROBE ERR",u[:70],str(e)[:120])
