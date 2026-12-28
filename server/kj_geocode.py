# SPDX-License-Identifier: AGPL-3.0-only
# kj_geocode.py — offline place-name -> (lat, lng, tz_offset) resolver for Karma Jyotisha.
#
# WHY: the ChatGPT (Go) model stalls when it has to produce latitude/longitude itself for a
# birth place ("I need to resolve the coordinates..."). This resolves a plain place string
# server-side so the model can pass place="Kolkata, India" and never touch coordinates.
#
# Source: the jhora-bundled world_cities_with_tz.csv (~162k cities incl. 4892 Indian).
# Format per row: [country, "City, Country", lat, lng, tz_name, tz_offset].
# The full index is loaded ONCE at process start — cheap under the persistent MCP process
# (would have been reloaded on every call under the old per-call-spawn supergateway).
import os, csv, re, sqlite3, threading, difflib

def _find_csv():
    # 1) a local override next to this file wins (lets us ship a curated CSV later)
    local = os.path.join(os.path.dirname(os.path.abspath(__file__)), "world_cities_with_tz.csv")
    if os.path.exists(local):
        return local
    # 2) the jhora-bundled data file
    try:
        import jhora
        p = os.path.join(os.path.dirname(jhora.__file__), "data", "world_cities_with_tz.csv")
        if os.path.exists(p):
            return p
    except Exception:
        pass
    return None

# Common historical / colonial names -> current CSV names
_ALIASES = {
    "calcutta": "kolkata", "bombay": "mumbai", "madras": "chennai", "bangalore": "bengaluru",
    "poona": "pune", "baroda": "vadodara", "trivandrum": "thiruvananthapuram",
    "cawnpore": "kanpur", "benares": "varanasi", "banaras": "varanasi",
    "pondicherry": "puducherry", "mysore": "mysuru", "mangalore": "mangaluru", "simla": "shimla",
    "cochin": "kochi", "panjim": "panaji", "vizag": "visakhapatnam", "allahabad": "prayagraj",
    "gauhati": "guwahati", "waltair": "visakhapatnam", "ootacamund": "udagamandalam",
    "new bombay": "navi mumbai", "gurugram": "gurgaon",
}
_COUNTRY_ALIASES = {
    "usa": "united states", "us": "united states", "u s a": "united states",
    "uk": "united kingdom", "u k": "united kingdom", "england": "united kingdom",
    "uae": "united arab emirates", "bharat": "india",
}

def _norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())).strip()

_INDEX = {}      # norm_city -> list of {name,country,lat,lng,tz,off}
_LOADED = False

def _load():
    global _LOADED
    if _LOADED:
        return
    path = _find_csv()
    if not path:
        _LOADED = True
        return
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            for row in csv.reader(f):
                if len(row) < 6:
                    continue
                country, cityfield, lat, lng, tzname, off = row[0], row[1], row[2], row[3], row[4], row[5]
                city = cityfield.split(",")[0].strip()
                try:
                    latf, lngf, offf = float(lat), float(lng), float(off)
                except Exception:
                    continue
                key = _norm(city)
                if not key:
                    continue
                _INDEX.setdefault(key, []).append({
                    "name": city, "country": country.strip(),
                    "lat": latf, "lng": lngf, "tz": tzname.strip(), "off": offf,
                })
    except Exception:
        pass
    _LOADED = True


# --- KJ-GEO-2026-11-16: canonical cities, state and country handling, ambiguity report -------------------------------------
# WHY: the data file has no population, so a bare name resolved to the FIRST row for that name: 13 of 69 major Indian cities
# (Raipur, Jodhpur, Udaipur, Kota, Aurangabad, Bilaspur, Rampur, Jalgaon, Kochi...) and 20 of 63 world cities (Los Angeles ->
# Mexico, Houston -> UK, Berlin -> Honduras, Colombo -> Brazil, Toronto -> Australia, London -> Ontario, Dhaka -> Bihar) landed in
# the wrong place, and a state word ("Aurangabad, Maharashtra") was ignored. A wrong place moves the ascendant. Each row below is the
# well-known city; at load it is snapped to the nearest same-country data row whose name starts with the same three letters (exact
# coordinates and time zone), else the listed coordinates are used. Rows are (key aliases, display name, country, lat, lng, tz, state).
_I = "Asia/Kolkata"
_CANON_ROWS = [
 (("mumbai","bombay"),"Mumbai","India",19.08,72.88,_I,"maharashtra"),(("delhi","new delhi"),"New Delhi","India",28.61,77.21,_I,"delhi"),
 (("bengaluru","bangalore"),"Bengaluru","India",12.97,77.59,_I,"karnataka"),(("hyderabad",),"Hyderabad","India",17.39,78.49,_I,"telangana"),
 (("ahmedabad",),"Ahmedabad","India",23.02,72.57,_I,"gujarat"),(("chennai","madras"),"Chennai","India",13.08,80.27,_I,"tamil nadu"),
 (("kolkata","calcutta"),"Kolkata","India",22.57,88.36,_I,"west bengal"),(("surat",),"Surat","India",21.17,72.83,_I,"gujarat"),
 (("pune","poona"),"Pune","India",18.52,73.86,_I,"maharashtra"),(("jaipur",),"Jaipur","India",26.91,75.79,_I,"rajasthan"),
 (("lucknow",),"Lucknow","India",26.85,80.95,_I,"uttar pradesh"),(("kanpur",),"Kanpur","India",26.45,80.35,_I,"uttar pradesh"),
 (("nagpur",),"Nagpur","India",21.15,79.09,_I,"maharashtra"),(("indore",),"Indore","India",22.72,75.86,_I,"madhya pradesh"),
 (("thane",),"Thane","India",19.22,72.98,_I,"maharashtra"),(("bhopal",),"Bhopal","India",23.26,77.41,_I,"madhya pradesh"),
 (("visakhapatnam","vizag"),"Visakhapatnam","India",17.69,83.22,_I,"andhra pradesh"),(("patna",),"Patna","India",25.59,85.14,_I,"bihar"),
 (("vadodara","baroda"),"Vadodara","India",22.31,73.18,_I,"gujarat"),(("ghaziabad",),"Ghaziabad","India",28.67,77.45,_I,"uttar pradesh"),
 (("ludhiana",),"Ludhiana","India",30.90,75.86,_I,"punjab"),(("agra",),"Agra","India",27.18,78.01,_I,"uttar pradesh"),
 (("nashik","nasik"),"Nashik","India",19.99,73.79,_I,"maharashtra"),(("faridabad",),"Faridabad","India",28.41,77.31,_I,"haryana"),
 (("meerut",),"Meerut","India",28.98,77.71,_I,"uttar pradesh"),(("rajkot",),"Rajkot","India",22.30,70.80,_I,"gujarat"),
 (("varanasi","benares","banaras"),"Varanasi","India",25.32,83.01,_I,"uttar pradesh"),(("srinagar",),"Srinagar","India",34.08,74.80,_I,"jammu and kashmir"),
 (("dhanbad",),"Dhanbad","India",23.80,86.43,_I,"jharkhand"),(("amritsar",),"Amritsar","India",31.63,74.87,_I,"punjab"),
 (("navi mumbai",),"Navi Mumbai","India",19.03,73.03,_I,"maharashtra"),(("prayagraj","allahabad"),"Prayagraj","India",25.43,81.85,_I,"uttar pradesh"),
 (("ranchi",),"Ranchi","India",23.34,85.31,_I,"jharkhand"),(("howrah",),"Howrah","India",22.59,88.31,_I,"west bengal"),
 (("coimbatore",),"Coimbatore","India",11.02,76.96,_I,"tamil nadu"),(("jabalpur",),"Jabalpur","India",23.18,79.95,_I,"madhya pradesh"),
 (("gwalior",),"Gwalior","India",26.22,78.18,_I,"madhya pradesh"),(("vijayawada",),"Vijayawada","India",16.51,80.65,_I,"andhra pradesh"),
 (("jodhpur",),"Jodhpur","India",26.24,73.02,_I,"rajasthan"),(("madurai",),"Madurai","India",9.93,78.12,_I,"tamil nadu"),
 (("raipur",),"Raipur","India",21.25,81.63,_I,"chhattisgarh"),(("kota",),"Kota","India",25.18,75.84,_I,"rajasthan"),
 (("guwahati","gauhati"),"Guwahati","India",26.14,91.74,_I,"assam"),(("chandigarh",),"Chandigarh","India",30.73,76.78,_I,"chandigarh"),
 (("solapur","sholapur"),"Solapur","India",17.66,75.91,_I,"maharashtra"),(("hubli","hubballi"),"Hubli","India",15.36,75.12,_I,"karnataka"),
 (("mysuru","mysore"),"Mysuru","India",12.30,76.64,_I,"karnataka"),(("tiruchirappalli","trichy"),"Tiruchirappalli","India",10.79,78.69,_I,"tamil nadu"),
 (("bareilly",),"Bareilly","India",28.35,79.43,_I,"uttar pradesh"),(("moradabad",),"Moradabad","India",28.84,78.78,_I,"uttar pradesh"),
 (("gurgaon","gurugram"),"Gurugram","India",28.46,77.03,_I,"haryana"),(("aligarh",),"Aligarh","India",27.88,78.08,_I,"uttar pradesh"),
 (("jalandhar",),"Jalandhar","India",31.33,75.58,_I,"punjab"),(("bhubaneswar",),"Bhubaneswar","India",20.30,85.82,_I,"odisha"),
 (("salem",),"Salem","India",11.66,78.15,_I,"tamil nadu"),(("warangal",),"Warangal","India",17.97,79.59,_I,"telangana"),
 (("guntur",),"Guntur","India",16.31,80.44,_I,"andhra pradesh"),(("saharanpur",),"Saharanpur","India",29.96,77.55,_I,"uttar pradesh"),
 (("gorakhpur",),"Gorakhpur","India",26.76,83.37,_I,"uttar pradesh"),(("bikaner",),"Bikaner","India",28.02,73.31,_I,"rajasthan"),
 (("amravati",),"Amravati","India",20.93,77.75,_I,"maharashtra"),(("noida",),"Noida","India",28.54,77.39,_I,"uttar pradesh"),
 (("jamshedpur",),"Jamshedpur","India",22.80,86.20,_I,"jharkhand"),(("bhilai",),"Bhilai","India",21.21,81.38,_I,"chhattisgarh"),
 (("cuttack",),"Cuttack","India",20.46,85.88,_I,"odisha"),(("kochi","cochin"),"Kochi","India",9.93,76.27,_I,"kerala"),
 (("nellore",),"Nellore","India",14.44,79.99,_I,"andhra pradesh"),(("bhavnagar",),"Bhavnagar","India",21.76,72.15,_I,"gujarat"),
 (("dehradun","dehra dun"),"Dehradun","India",30.32,78.03,_I,"uttarakhand"),(("durgapur",),"Durgapur","India",23.55,87.32,_I,"west bengal"),
 (("asansol",),"Asansol","India",23.68,86.98,_I,"west bengal"),(("rourkela",),"Rourkela","India",22.26,84.85,_I,"odisha"),
 (("nanded",),"Nanded","India",19.15,77.32,_I,"maharashtra"),(("kolhapur",),"Kolhapur","India",16.70,74.24,_I,"maharashtra"),
 (("ajmer",),"Ajmer","India",26.45,74.64,_I,"rajasthan"),(("akola",),"Akola","India",20.71,77.00,_I,"maharashtra"),
 (("gulbarga","kalaburagi"),"Kalaburagi","India",17.33,76.83,_I,"karnataka"),(("jamnagar",),"Jamnagar","India",22.47,70.07,_I,"gujarat"),
 (("ujjain",),"Ujjain","India",23.18,75.78,_I,"madhya pradesh"),(("siliguri",),"Siliguri","India",26.73,88.40,_I,"west bengal"),
 (("jhansi",),"Jhansi","India",25.45,78.57,_I,"uttar pradesh"),(("jammu",),"Jammu","India",32.73,74.86,_I,"jammu and kashmir"),
 (("sangli",),"Sangli","India",16.86,74.56,_I,"maharashtra"),(("mangalore","mangaluru"),"Mangaluru","India",12.91,74.86,_I,"karnataka"),
 (("erode",),"Erode","India",11.34,77.72,_I,"tamil nadu"),(("belgaum","belagavi"),"Belagavi","India",15.85,74.50,_I,"karnataka"),
 (("tirunelveli",),"Tirunelveli","India",8.73,77.70,_I,"tamil nadu"),(("malegaon",),"Malegaon","India",20.55,74.53,_I,"maharashtra"),
 (("gaya",),"Gaya","India",24.80,85.00,_I,"bihar"),(("jalgaon",),"Jalgaon","India",21.00,75.57,_I,"maharashtra"),
 (("udaipur",),"Udaipur","India",24.59,73.71,_I,"rajasthan"),(("thiruvananthapuram","trivandrum"),"Thiruvananthapuram","India",8.52,76.94,_I,"kerala"),
 (("kozhikode","calicut"),"Kozhikode","India",11.26,75.78,_I,"kerala"),(("thrissur","trichur"),"Thrissur","India",10.53,76.21,_I,"kerala"),
 (("kollam","quilon"),"Kollam","India",8.89,76.61,_I,"kerala"),(("tirupati",),"Tirupati","India",13.63,79.42,_I,"andhra pradesh"),
 (("vellore",),"Vellore","India",12.92,79.13,_I,"tamil nadu"),(("latur",),"Latur","India",18.40,76.58,_I,"maharashtra"),
 (("panaji","panjim"),"Panaji","India",15.50,73.83,_I,"goa"),(("shimla","simla"),"Shimla","India",31.10,77.17,_I,"himachal pradesh"),
 (("imphal",),"Imphal","India",24.82,93.94,_I,"manipur"),(("shillong",),"Shillong","India",25.57,91.88,_I,"meghalaya"),
 (("aizawl",),"Aizawl","India",23.73,92.72,_I,"mizoram"),(("gangtok",),"Gangtok","India",27.34,88.61,_I,"sikkim"),
 (("agartala",),"Agartala","India",23.83,91.28,_I,"tripura"),(("puducherry","pondicherry"),"Puducherry","India",11.93,79.83,_I,"puducherry"),
 (("sagar",),"Sagar","India",23.84,78.74,_I,"madhya pradesh"),(("rewa",),"Rewa","India",24.53,81.30,_I,"madhya pradesh"),
 (("hisar",),"Hisar","India",29.15,75.72,_I,"haryana"),(("rohtak",),"Rohtak","India",28.90,76.59,_I,"haryana"),
 (("panipat",),"Panipat","India",29.39,76.97,_I,"haryana"),(("ambala",),"Ambala","India",30.38,76.78,_I,"haryana"),
 (("patiala",),"Patiala","India",30.34,76.39,_I,"punjab"),(("haridwar",),"Haridwar","India",29.95,78.16,_I,"uttarakhand"),
 (("rishikesh",),"Rishikesh","India",30.09,78.27,_I,"uttarakhand"),(("mathura",),"Mathura","India",27.49,77.67,_I,"uttar pradesh"),
 (("ayodhya",),"Ayodhya","India",26.80,82.20,_I,"uttar pradesh"),(("korba",),"Korba","India",22.35,82.68,_I,"chhattisgarh"),
 (("durg",),"Durg","India",21.19,81.28,_I,"chhattisgarh"),
 # same name in two states: the first row of a name is the primary (larger) city when no state is given
 (("aurangabad",),"Chhatrapati Sambhajinagar (Aurangabad)","India",19.88,75.34,_I,"maharashtra"),(("aurangabad",),"Aurangabad","India",24.75,84.37,_I,"bihar"),
 (("bilaspur",),"Bilaspur","India",22.08,82.15,_I,"chhattisgarh"),(("bilaspur",),"Bilaspur","India",31.33,76.76,_I,"himachal pradesh"),
 (("hamirpur",),"Hamirpur","India",31.69,76.52,_I,"himachal pradesh"),(("hamirpur",),"Hamirpur","India",25.95,80.15,_I,"uttar pradesh"),
 (("rampur",),"Rampur","India",28.80,79.03,_I,"uttar pradesh"),(("rampur",),"Rampur","India",31.45,77.63,_I,"himachal pradesh"),
 (("raigarh",),"Raigarh","India",21.90,83.40,_I,"chhattisgarh"),
 (("pratapgarh",),"Pratapgarh","India",25.90,81.99,_I,"uttar pradesh"),(("pratapgarh",),"Pratapgarh","India",24.03,74.78,_I,"rajasthan"),
 # world cities that resolved to a different, smaller place of the same name
 (("los angeles",),"Los Angeles","United States",34.05,-118.24,"America/Los_Angeles",""),(("houston",),"Houston","United States",29.76,-95.37,"America/Chicago",""),
 (("san francisco",),"San Francisco","United States",37.77,-122.42,"America/Los_Angeles",""),(("washington","washington dc"),"Washington","United States",38.91,-77.04,"America/New_York",""),
 (("boston",),"Boston","United States",42.36,-71.06,"America/New_York",""),(("dallas",),"Dallas","United States",32.78,-96.80,"America/Chicago",""),
 (("miami",),"Miami","United States",25.76,-80.19,"America/New_York",""),(("portland",),"Portland","United States",45.52,-122.68,"America/Los_Angeles",""),
 (("toronto",),"Toronto","Canada",43.70,-79.40,"America/Toronto",""),(("london",),"London","United Kingdom",51.51,-0.13,"Europe/London",""),
 (("leicester",),"Leicester","United Kingdom",52.64,-1.13,"Europe/London",""),(("cambridge",),"Cambridge","United Kingdom",52.21,0.12,"Europe/London",""),
 (("oxford",),"Oxford","United Kingdom",51.75,-1.26,"Europe/London",""),(("berlin",),"Berlin","Germany",52.52,13.40,"Europe/Berlin",""),
 (("dhaka",),"Dhaka","Bangladesh",23.81,90.41,"Asia/Dhaka",""),(("colombo",),"Colombo","Sri Lanka",6.93,79.86,"Asia/Colombo",""),
 (("perth",),"Perth","Australia",-31.95,115.86,"Australia/Perth",""),(("port louis",),"Port Louis","Mauritius",-20.16,57.50,"Indian/Mauritius",""),
 (("georgetown",),"Georgetown","Guyana",6.80,-58.16,"America/Guyana",""),(("kingston",),"Kingston","Jamaica",17.97,-76.79,"America/Jamaica",""),

 # world cities added 17 Nov after the test grid found 10 of 50 world places still resolving wrongly by bare name (Kabul, Anchorage, Buenos Aires, Santiago, Lima, Adelaide, Chatham Islands, Apia, Kiritimati, McMurdo)
 (("kabul",),"Kabul","Afghanistan",34.53,69.17,"Asia/Kabul",""),
 (("tehran",),"Tehran","Iran",35.69,51.39,"Asia/Tehran",""),
 (("karachi",),"Karachi","Pakistan",24.86,67.01,"Asia/Karachi",""),
 (("lahore",),"Lahore","Pakistan",31.55,74.34,"Asia/Karachi",""),
 (("islamabad",),"Islamabad","Pakistan",33.68,73.05,"Asia/Karachi",""),
 (("kathmandu",),"Kathmandu","Nepal",27.72,85.32,"Asia/Kathmandu",""),
 (("dubai",),"Dubai","United Arab Emirates",25.2,55.27,"Asia/Dubai",""),
 (("abu dhabi",),"Abu Dhabi","United Arab Emirates",24.45,54.38,"Asia/Dubai",""),
 (("riyadh",),"Riyadh","Saudi Arabia",24.71,46.68,"Asia/Riyadh",""),
 (("doha",),"Doha","Qatar",25.29,51.53,"Asia/Qatar",""),
 (("muscat",),"Muscat","Oman",23.59,58.41,"Asia/Muscat",""),
 (("kuwait city",),"Kuwait City","Kuwait",29.38,47.99,"Asia/Kuwait",""),
 (("singapore",),"Singapore","Singapore",1.35,103.82,"Asia/Singapore",""),
 (("kuala lumpur",),"Kuala Lumpur","Malaysia",3.14,101.69,"Asia/Kuala_Lumpur",""),
 (("bangkok",),"Bangkok","Thailand",13.76,100.5,"Asia/Bangkok",""),
 (("jakarta",),"Jakarta","Indonesia",-6.21,106.85,"Asia/Jakarta",""),
 (("manila",),"Manila","Philippines",14.6,120.98,"Asia/Manila",""),
 (("hong kong",),"Hong Kong","Hong Kong",22.32,114.17,"Asia/Hong_Kong",""),
 (("shanghai",),"Shanghai","China",31.23,121.47,"Asia/Shanghai",""),
 (("beijing",),"Beijing","China",39.9,116.41,"Asia/Shanghai",""),
 (("tokyo",),"Tokyo","Japan",35.68,139.65,"Asia/Tokyo",""),
 (("seoul",),"Seoul","South Korea",37.57,126.98,"Asia/Seoul",""),
 (("yangon",),"Yangon","Myanmar",16.84,96.17,"Asia/Yangon",""),
 (("thimphu",),"Thimphu","Bhutan",27.47,89.64,"Asia/Thimphu",""),
 (("new york",),"New York","United States",40.71,-74.01,"America/New_York",""),
 (("chicago",),"Chicago","United States",41.88,-87.63,"America/Chicago",""),
 (("vancouver",),"Vancouver","Canada",49.28,-123.12,"America/Vancouver",""),
 (("montreal",),"Montreal","Canada",45.5,-73.57,"America/Toronto",""),
 (("honolulu",),"Honolulu","United States",21.31,-157.86,"Pacific/Honolulu",""),
 (("anchorage",),"Anchorage","United States",61.22,-149.9,"America/Anchorage",""),
 (("mexico city",),"Mexico City","Mexico",19.43,-99.13,"America/Mexico_City",""),
 (("sao paulo",),"Sao Paulo","Brazil",-23.55,-46.63,"America/Sao_Paulo",""),
 (("rio de janeiro",),"Rio de Janeiro","Brazil",-22.91,-43.17,"America/Sao_Paulo",""),
 (("buenos aires",),"Buenos Aires","Argentina",-34.6,-58.38,"America/Argentina/Buenos_Aires",""),
 (("santiago",),"Santiago","Chile",-33.45,-70.67,"America/Santiago",""),
 (("lima",),"Lima","Peru",-12.05,-77.04,"America/Lima",""),
 (("bogota",),"Bogota","Colombia",4.71,-74.07,"America/Bogota",""),
 (("caracas",),"Caracas","Venezuela",10.48,-66.9,"America/Caracas",""),
 (("punta arenas",),"Punta Arenas","Chile",-53.16,-70.92,"America/Punta_Arenas",""),
 (("ushuaia",),"Ushuaia","Argentina",-54.8,-68.3,"America/Argentina/Ushuaia",""),
 (("paris",),"Paris","France",48.86,2.35,"Europe/Paris",""),
 (("madrid",),"Madrid","Spain",40.42,-3.7,"Europe/Madrid",""),
 (("rome",),"Rome","Italy",41.9,12.5,"Europe/Rome",""),
 (("moscow",),"Moscow","Russia",55.76,37.62,"Europe/Moscow",""),
 (("amsterdam",),"Amsterdam","Netherlands",52.37,4.9,"Europe/Amsterdam",""),
 (("zurich",),"Zurich","Switzerland",47.38,8.54,"Europe/Zurich",""),
 (("vienna",),"Vienna","Austria",48.21,16.37,"Europe/Vienna",""),
 (("dublin",),"Dublin","Ireland",53.35,-6.26,"Europe/Dublin",""),
 (("reykjavik",),"Reykjavik","Iceland",64.15,-21.94,"Atlantic/Reykjavik",""),
 (("oslo",),"Oslo","Norway",59.91,10.75,"Europe/Oslo",""),
 (("tromso",),"Tromso","Norway",69.65,18.96,"Europe/Oslo",""),
 (("longyearbyen",),"Longyearbyen","Svalbard and Jan Mayen",78.22,15.63,"Arctic/Longyearbyen",""),
 (("stockholm",),"Stockholm","Sweden",59.33,18.07,"Europe/Stockholm",""),
 (("istanbul",),"Istanbul","Turkey",41.01,28.98,"Europe/Istanbul",""),
 (("athens",),"Athens","Greece",37.98,23.73,"Europe/Athens",""),
 (("cairo",),"Cairo","Egypt",30.04,31.24,"Africa/Cairo",""),
 (("lagos",),"Lagos","Nigeria",6.52,3.38,"Africa/Lagos",""),
 (("nairobi",),"Nairobi","Kenya",-1.29,36.82,"Africa/Nairobi",""),
 (("johannesburg",),"Johannesburg","South Africa",-26.2,28.05,"Africa/Johannesburg",""),
 (("cape town",),"Cape Town","South Africa",-33.92,18.42,"Africa/Johannesburg",""),
 (("addis ababa",),"Addis Ababa","Ethiopia",9.03,38.74,"Africa/Addis_Ababa",""),
 (("casablanca",),"Casablanca","Morocco",33.57,-7.59,"Africa/Casablanca",""),
 (("sydney",),"Sydney","Australia",-33.87,151.21,"Australia/Sydney",""),
 (("melbourne",),"Melbourne","Australia",-37.81,144.96,"Australia/Melbourne",""),
 (("brisbane",),"Brisbane","Australia",-27.47,153.03,"Australia/Brisbane",""),
 (("adelaide",),"Adelaide","Australia",-34.93,138.6,"Australia/Adelaide",""),
 (("auckland",),"Auckland","New Zealand",-36.85,174.76,"Pacific/Auckland",""),
 (("wellington",),"Wellington","New Zealand",-41.29,174.78,"Pacific/Auckland",""),
 (("apia",),"Apia","Samoa",-13.83,-171.77,"Pacific/Apia",""),
 (("pago pago",),"Pago Pago","American Samoa",-14.28,-170.7,"Pacific/Pago_Pago",""),
 (("kiritimati",),"Kiritimati","Kiribati",1.87,-157.43,"Pacific/Kiritimati",""),
 (("suva",),"Suva","Fiji",-18.14,178.44,"Pacific/Fiji",""),
 (("mcmurdo","mcmurdo station"),"McMurdo Station","Antarctica",-77.85,166.67,"Antarctica/McMurdo",""),
 (("chatham islands","chatham island"),"Chatham Islands","New Zealand",-43.95,-176.55,"Pacific/Chatham",""),
]
_STATES = {"andhra pradesh","arunachal pradesh","assam","bihar","chhattisgarh","goa","gujarat","haryana","himachal pradesh","jharkhand","karnataka","kerala",
 "madhya pradesh","maharashtra","manipur","meghalaya","mizoram","nagaland","odisha","punjab","rajasthan","sikkim","tamil nadu","telangana","tripura",
 "uttar pradesh","uttarakhand","west bengal","delhi","jammu and kashmir","ladakh","chandigarh","puducherry",
 "andaman and nicobar islands","lakshadweep","dadra and nagar haveli and daman and diu"}
_STATE_ABBR = {"mh":"maharashtra","mp":"madhya pradesh","hp":"himachal pradesh","ap":"andhra pradesh","tn":"tamil nadu","wb":"west bengal","gj":"gujarat","rj":"rajasthan",
 "br":"bihar","jh":"jharkhand","cg":"chhattisgarh","ka":"karnataka","kl":"kerala","pb":"punjab","hr":"haryana","uk":"uttarakhand","ts":"telangana","od":"odisha",
 "up":"uttar pradesh","jk":"jammu and kashmir"}
_STATE_ALIASES = {"orissa":"odisha","uttaranchal":"uttarakhand","chattisgarh":"chhattisgarh","bengal":"west bengal",
 "chhatisgarh":"chhattisgarh","chattishgarh":"chhattisgarh","uttrakhand":"uttarakhand","tamilnadu":"tamil nadu","telengana":"telangana","maharastra":"maharashtra",
 "maharashtra state":"maharashtra","gujrat":"gujarat","hariyana":"haryana","panjab":"punjab","karnatak":"karnataka","himachal":"himachal pradesh","arunachal":"arunachal pradesh",
 "uttarpradesh":"uttar pradesh","madhyapradesh":"madhya pradesh","andhrapradesh":"andhra pradesh","westbengal":"west bengal","u p":"uttar pradesh","m p":"madhya pradesh",
 "h p":"himachal pradesh","a p":"andhra pradesh","w b":"west bengal","t n":"tamil nadu","j k":"jammu and kashmir","jammu kashmir":"jammu and kashmir","jammu":"jammu and kashmir",
 "kashmir":"jammu and kashmir","new delhi":"delhi","national capital territory of delhi":"delhi","delhi ncr":"delhi","nct of delhi":"delhi","pondicherry":"puducherry","andaman and nicobar":"andaman and nicobar islands",
 "andaman nicobar":"andaman and nicobar islands","daman and diu":"dadra and nagar haveli and daman and diu","dadra and nagar haveli":"dadra and nagar haveli and daman and diu"}
_CANON_IDX = {}       # key -> list of records (primary first)
_CANON_BUILT = False

def _build_canon():
    global _CANON_BUILT
    if _CANON_BUILT:
        return
    _load()
    grid = {}
    for recs in _INDEX.values():
        for c in recs:
            grid.setdefault((int(c["lat"] // 1), int(c["lng"] // 1)), []).append(c)
    for keys, disp, country, lat, lng, tz, state in _CANON_ROWS:
        rec = {"name": disp, "country": country, "lat": lat, "lng": lng, "tz": tz, "off": 5.5 if tz == "Asia/Kolkata" else 0.0, "state": state, "source": "canonical"}
        best = None
        g0, g1 = int(lat // 1), int(lng // 1)
        for a in (g0 - 1, g0, g0 + 1):
            for b in (g1 - 1, g1, g1 + 1):
                for c in grid.get((a, b), ()):
                    if _norm(c["country"]) != _norm(country):
                        continue
                    d = max(abs(c["lat"] - lat), abs(c["lng"] - lng))
                    same_name = _norm(c["name"])[:3] == keys[0][:3]
                    # same first three letters within 0.35 deg, or any spelling within 0.03 deg (Haora, Sholapur, Cochin, Saugor)
                    if (same_name and d <= 0.35 or d <= 0.03) and (best is None or d < best[0]):
                        best = (d, c)
        if best:   # exact coordinates and time zone from the data row, our display name
            rec.update(lat=best[1]["lat"], lng=best[1]["lng"], tz=best[1]["tz"] or tz, off=best[1]["off"])
        for k in keys:
            _CANON_IDX.setdefault(_norm(k), []).append(rec)
    _CANON_BUILT = True

def _classify_tail(part):
    """A trailing comma part: ('state', name) for an Indian state, ('country', name) otherwise."""
    p = _norm(part)
    p = _STATE_ALIASES.get(p, p)
    if p in _STATES:
        return ("state", p)
    if p in _STATE_ABBR and p != "uk":   # "UK" means the United Kingdom here, never Uttarakhand
        return ("state", _STATE_ABBR[p])
    return ("country", _COUNTRY_ALIASES.get(p, p))

def _strip_tail_words(raw):
    """No comma: 'Aurangabad Maharashtra India' -> ('aurangabad', state, country)."""
    words = _norm(raw).split()
    state = country = None
    for _ in range(2):
        for n in (3, 2, 1):
            if len(words) > n:
                tail = " ".join(words[-n:])
                t = _STATE_ALIASES.get(tail, tail)
                if t in _STATES and not state:
                    state = t; words = words[:-n]; break
                if t in ("india", "bharat") and not country:
                    country = "india"; words = words[:-n]; break
    return " ".join(words), state, country

# --- KJ-GEO2-2026-12-24: every Indian place with its state ----------------------------------------------------------------------
# WHY: outside the list above the state was read and then ignored: the first Indian row of that name won, so "Kharagpur, West Bengal" gave
# the Bihar town, "Hajipur, Bihar" gave Punjab and "Samana, Punjab" gave nothing. kj_india_places.db holds 549,029 Indian places with state,
# district and population (GeoNames, CC BY 4.0, the same source as the city list). It is read from disk, so it costs no worker memory.
_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kj_india_places.db")
_DB = None
_DB_LOCK = threading.Lock()
_COUNTRIES = set()
# States that were cut out of another one: a birth paper from before the split names the old state ("Ranchi, Bihar").
_SPLIT = {"uttar pradesh": ("uttarakhand",), "bihar": ("jharkhand",), "madhya pradesh": ("chhattisgarh",), "andhra pradesh": ("telangana",),
 "jammu and kashmir": ("ladakh",), "punjab": ("haryana", "chandigarh", "himachal pradesh"), "haryana": ("chandigarh",), "tamil nadu": ("puducherry",),
 "assam": ("meghalaya", "nagaland", "mizoram", "arunachal pradesh"), "goa": ("dadra and nagar haveli and daman and diu",),
 "delhi": ("haryana", "uttar pradesh"), "gujarat": ("dadra and nagar haveli and daman and diu",)}
_DELHI = (28.65, 77.2)   # "Noida, Delhi": the next-door states count only close to the city

def _fold(k):
    """Sound spelling: Sangareddy = Sangareddi, Baramulla = Baramula."""
    k = k.replace(" ", "")
    for a, b in (("ee", "i"), ("oo", "u"), ("ou", "u"), ("ph", "f"), ("w", "v"), ("y", "i"), ("z", "j"), ("ck", "k"), ("x", "ks")):
        k = k.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", re.sub(r"(?<=[bdgjkpt])h", "", k))

def _db_rows(key, sound=False):
    """All Indian places with this name; "main" is 0 for another spelling of the name. sound: towns whose name sounds the same."""
    global _DB
    if not key:
        return []
    cols = "p.name,p.state,p.district,p.lat,p.lng,p.pop,p.seat,p.old,p.near"
    try:
        with _DB_LOCK:
            if _DB is None:
                if not os.path.exists(_DB_PATH):
                    return []
                _DB = sqlite3.connect("file:" + _DB_PATH + "?mode=ro&immutable=1", uri=True, check_same_thread=False)
            if sound:
                rows = _DB.execute("SELECT " + cols + ",1 FROM f JOIN p ON p.id=f.id WHERE f.fold=?", (_fold(key),)).fetchall()
            else:
                rows = _DB.execute("SELECT " + cols + ",k.main FROM k JOIN p ON p.id=k.id WHERE k.key=?", (key,)).fetchall()
    except Exception:
        return []
    return [{"name": r[0], "country": "India", "lat": r[3], "lng": r[4], "tz": _I, "off": 5.5, "state": r[1], "district": r[2],
             "pop": r[5], "seat": r[6], "old": r[7], "near": (r[8] or "").split("|"), "main": r[9]} for r in rows]

def _weight(c):
    # A town with a counted population or a district seat beats a village without one; the city list already in use beats an unknown row.
    return (c["pop"] >= 5000 or c["seat"] >= 2 or bool(c["old"]), max(c["pop"], 20000 if c["seat"] >= 3 else 0), c["old"], c["seat"], c["main"])

def _far(a, b, d=0.15):
    return max(abs(a["lat"] - b["lat"]), abs(a["lng"] - b["lng"])) > d

def _dname(c):
    d = re.sub(r"\s+district$", "", c.get("district") or "", flags=re.I)
    return c["name"] if not d or _norm(d) == _norm(c["name"]) else c["name"] + " (" + d + " district)"

def _db_same(c, key):
    return any(r["lat"] == c["lat"] and r["lng"] == c["lng"] for r in _db_rows(key))

def _near_spelling(key, state):
    """Real towns of that state written almost the same: "Tadipatri" and "Tadpatri", "Chilakaluripet" and "Chilakalurupet"."""
    if len(key) < 6 or not state:
        return []
    f = _fold(key); hits = []
    try:
        with _DB_LOCK:
            rows = _DB.execute("SELECT f.fold, p.name FROM t JOIN f ON f.id=t.id JOIN p ON p.id=t.id WHERE t.state=? AND t.first=?", (state, f[:1])).fetchall()
    except Exception:
        return []
    for w, name in rows:
        if abs(len(w) - len(f)) <= 2:
            m = difflib.SequenceMatcher(None, w, f)
            r = m.ratio() if m.quick_ratio() >= 0.87 else 0
            if r >= 0.87:
                hits.append((r, w))
    if not hits:
        return []
    top = max(hits)[0]
    out = []
    for r, w in hits:
        if r == top:
            out += [c for c in _db_rows(w, True) if c["state"] == state and c["pop"] >= 5000]
    return out

def _db_big(key, state):
    """True when that state itself has a real town of this name today."""
    return any(c["state"] == state and (c["pop"] >= 20000 or c["seat"] >= 3) for c in _db_rows(key))

def _pick_india(key, state, district, sound=False):
    """Best Indian place for a name, in the state (and district) that was given. None when the name is unknown in India, or unknown in that state."""
    rows = _db_rows(key, sound)
    if state:
        olds = _SPLIT.get(state, ())
        rows = [c for c in rows if c["state"] == state or state in c["near"] or (c["state"] in olds and (state != "delhi" or not _far(c, {"lat": _DELHI[0], "lng": _DELHI[1]}, 0.6)))]
        # the state as it is today wins, except when only the split-off state or the other side of the border has a real town of that name
        here = [c for c in rows if c["state"] == state]
        there = [c for c in rows if c["state"] != state and _weight(c)[0]]
        if here and there and max(c["pop"] for c in there) >= 10 * max(500, max(c["pop"] for c in here)) and not any(c["seat"] >= 3 for c in here):
            rows = here + there
        elif here:
            rows = here
    main = [c for c in rows if c["main"]]
    if main:   # another spelling of a different town counts only when every place with the name itself is a small village
        rows = main if any(c["pop"] >= 1000 or c["old"] or c["seat"] for c in main) else [c for c in rows if c["main"] or c["pop"] >= 15000]
    if not rows:
        return None
    if district:
        d = district
        f = [c for c in rows if _norm(re.sub(r"\s+district$", "", c["district"] or "", flags=re.I)) == d]
        if not f:   # the district may be spelled differently or be named after a town: take the places near that town
            t = [c for c in _db_rows(d) if (not state or c["state"] == state)]
            if t:
                t = max(t, key=_weight)
                f = sorted((c for c in rows if not _far(c, t, 1.2)), key=lambda c: abs(c["lat"] - t["lat"]) + abs(c["lng"] - t["lng"]))[:1]
        rows = f or rows
    rows.sort(key=_weight, reverse=True)
    best = rows[0]
    # the town this name has always given stays, unless the other one is clearly the bigger town
    prev = next((c for c in sorted(rows, key=lambda c: (c["old"], _weight(c)), reverse=True) if c["old"]), None)
    if prev and prev is not best and (not _far(prev, best, 0.35) or not (best["pop"] >= 20000 and best["pop"] >= 5 * (prev["pop"] or 10000) or best["seat"] >= 3 > prev["seat"] and best["pop"] >= prev["pop"])):
        best = prev
    if state and not sound and not _weight(best)[0]:
        # the exact spelling is only a village without a counted population, or lies in the split-off state: a real town of the given state
        # that sounds the same is what people mean ("Ananthapuram, Andhra Pradesh" is Anantapur); the village stays listed
        big = [c for c in _db_rows(key, True) + ([] if best["state"] == state else _near_spelling(key, state)) if c["state"] == state and c["pop"] >= 20000 and _far(c, best)]
        if big and not district:
            best = max(big, key=_weight); rows = [best] + rows
    others = [c for c in rows if c is not best and _far(c, best)]
    # clear when the rest are villages without a counted population, or at least ten times smaller
    unsure = others[:3] if best["pop"] >= 20000 and best is rows[0] and state and not any(_weight(c)[0] for c in others) and not _db_same(best, key) else [c for c in others if not _weight(best)[0] or (c["pop"] * 10 >= best["pop"] and _weight(c)[0])]
    if prev and prev is not best and _far(prev, best) and not any(c is prev for c in unsure):   # another town than before: name the earlier one too
        unsure = [prev] + unsure
    r = {k: best[k] for k in ("name", "country", "lat", "lng", "tz", "off", "state")}
    if not _weight(best)[0] or unsure and any(c["state"] == best["state"] for c in unsure):   # a village is always named with its district
        r["name"] = _dname(best)
    seen, alts = set(), []
    for c in unsure:
        if c["state"] == best["state"] and not c["district"]:
            continue
        if (c["state"], c["district"]) not in seen and len(alts) < 3:
            seen.add((c["state"], c["district"]))
            alts.append({"name": _dname(c) if c["state"] == best["state"] else c["name"], "state": c["state"], "country": "India", "lat": c["lat"], "lng": c["lng"]})
    return {**r, "matched": key, "ambiguous": bool(alts), "alternatives": alts, "source": "india"}
# --- end KJ-GEO2 ----------------------------------------------------------------------------------------------------------------------------
# --- end KJ-GEO ---------------------------------------------------------------------------------------------------------------------------

def _pick(cands, country_hint):
    if not cands:
        return None
    if country_hint:
        f = [c for c in cands if _norm(c["country"]) == country_hint or country_hint in _norm(c["country"])]
        if f:
            return f[0]
    else:
        # no country given: bias to India (the product's audience) when an exact India match exists
        ind = [c for c in cands if _norm(c["country"]) == "india"]
        if ind:
            return ind[0]
    return cands[0]

def resolve_place(place):
    """place: free string like 'Kolkata', 'Kolkata, India', 'Aurangabad, Maharashtra', 'Pune Maharashtra India', 'London, UK'.
    Returns {name,country,lat,lng,tz,off,matched, ambiguous, alternatives} or None if nothing sensible is found.
    KJ-GEO-2026-11-16: canonical well-known cities first, Indian state words respected, and an ambiguity report (other cities with the
    same name more than 1 degree away) so the caller can confirm the place with the user."""
    _load()
    if not place or not str(place).strip():
        return None
    parts = [p for p in re.split(r"[,/]", str(place)) if p.strip()]
    country_hint = state_hint = district_hint = None
    if not _COUNTRIES:
        _COUNTRIES.update(_norm(c["country"]) for recs in _INDEX.values() for c in recs)
    tails = [_classify_tail(t) for t in parts[1:]]
    for i, (kind, val) in enumerate(tails):
        if kind == "state":
            state_hint = state_hint or val
        elif val in _COUNTRIES or i == len(tails) - 1:
            country_hint = val
        else:
            district_hint = district_hint or re.sub(r"\s+(district|dist|distt|zila|jila)$", "", val)
    if country_hint and country_hint not in _COUNTRIES and (state_hint or len(tails) == 1):   # "Samana, Punjab, Patiala" or "Samana, Patiala"
        _d = re.sub(r"\s+(district|dist|distt|zila|jila)$", "", country_hint)
        if state_hint or any(_norm(re.sub(r"\s+district$", "", c["district"] or "", flags=re.I)) == _d for c in _db_rows(parts and _norm(parts[0]))):
            district_hint = district_hint or _d; country_hint = "india"
    if len(parts) <= 1:
        stripped, st, ct = _strip_tail_words(place)
        if st and not ct and any(_weight(c)[0] for c in _db_rows(_norm(place))):   # "Koch Bihar" is one name, not "Koch" in Bihar
            st = None
        if st or ct:
            parts = [stripped]; state_hint = st; country_hint = ct
    if state_hint and not country_hint:
        country_hint = "india"
    city_raw = _norm(parts[0]) if parts else _norm(place)
    city_raw = _ALIASES.get(city_raw, city_raw)
    full = _norm(place)

    # 0) curated canonical city (state and country words respected)
    _build_canon()
    for key in (city_raw, _ALIASES.get(full, full)):
        ents = _CANON_IDX.get(key)
        if not ents:
            continue
        pool = ents
        if state_hint == "delhi" and key != "delhi" and key != "new delhi":   # "Noida, Delhi", "Gurgaon, Delhi"
            pool = [e for e in pool if not _far(e, {"lat": _DELHI[0], "lng": _DELHI[1]}, 0.6)]
        elif state_hint:
            pool = [e for e in pool if e.get("state") == state_hint]
        if country_hint:
            pool = [e for e in pool if _norm(e["country"]) == country_hint or country_hint in _norm(e["country"])]
        elif not state_hint and not any(_norm(e["country"]) == "india" for e in pool):
            pass
        if pool:
            r = pool[0]
            alts = [{"name": e["name"], "state": e.get("state", ""), "country": e["country"], "lat": e["lat"], "lng": e["lng"]} for e in ents if e is not r][:3]
            amb = bool(alts) and not state_hint and not country_hint
            return {**r, "matched": key, "ambiguous": amb, "alternatives": alts if amb else []}

    # 0b) Indian places with their state: a state, a district or "India" was given
    if country_hint == "india":
        for key in dict.fromkeys((city_raw, _ALIASES.get(full, full), _norm(parts[0]) if parts else "")):
            if state_hint and not district_hint and key in _CANON_IDX:   # a well-known city under the state it belonged to before a split
                old = [e for e in _CANON_IDX[key] if e.get("state") in _SPLIT.get(state_hint, ())]
                r = _pick_india(key, state_hint, None)
                if old and not _db_big(key, state_hint):
                    return {**old[0], "matched": key, "ambiguous": False, "alternatives": []}
            r = _pick_india(key, state_hint, district_hint)
            if r:
                return r
        for key in dict.fromkeys((city_raw, _norm(parts[0]) if parts else "")):   # the same name written another way
            r = _pick_india(key, state_hint, district_hint, sound=True)
            if r:
                return r
        if state_hint in ("punjab", "west bengal"):   # births before 1947: "Lahore, Punjab", "Dhaka, Bengal"
            for c in _INDEX.get(city_raw, []):
                if c["country"] == ("Pakistan" if state_hint == "punjab" else "Bangladesh"):
                    return {**c, "matched": city_raw, "ambiguous": False, "alternatives": [], "source": "data"}
        if state_hint:   # the name exists in India but not in that state: use it, and say so by listing it as a guess
            r = next((x for x in (_pick_india(k, None, None) for k in dict.fromkeys((city_raw, _norm(parts[0]) if parts else ""))) if x), None)
            if r:
                return {**r, "ambiguous": True, "alternatives": r["alternatives"] or [{"name": r["name"], "state": r["state"], "country": "India", "lat": r["lat"], "lng": r["lng"]}]}
        # a longer name that starts with a town of that state ("Kharagpur Railway Settlement"), never a town in another country
        words = city_raw.split()
        for n in range(len(words) - 1, 0, -1):
            k = " ".join(words[:n]); k = _ALIASES.get(k, k)
            e = next((e for e in _CANON_IDX.get(k, []) if e["country"] == "India" and (not state_hint or e.get("state") == state_hint)), None)
            if e:
                return {**e, "matched": k, "ambiguous": False, "alternatives": []}
            r = _pick_india(k, state_hint, district_hint) if len(k) >= 4 and any(_weight(c)[0] for c in _db_rows(k)) else None
            if r:
                return {**r, "ambiguous": True, "alternatives": r["alternatives"] or [{"name": r["name"], "state": r["state"], "country": "India", "lat": r["lat"], "lng": r["lng"]}]}
        # births before 1947: "Lahore, India"
        for c in _INDEX.get(city_raw, []):
            if c["country"] in ("Pakistan", "Bangladesh", "Myanmar", "Nepal", "Sri Lanka", "Bhutan"):
                return {**c, "matched": city_raw, "ambiguous": False, "alternatives": [], "source": "data"}
        return None

    def _fin(r, key):
        alts = []
        if not state_hint and not country_hint:
            for c in _INDEX.get(key, []):
                if c is not r and (abs(c["lat"] - r["lat"]) > 1 or abs(c["lng"] - r["lng"]) > 1) and len(alts) < 3:
                    alts.append({"name": c["name"], "country": c["country"], "lat": c["lat"], "lng": c["lng"]})
        return {**r, "matched": key, "ambiguous": bool(alts), "alternatives": alts, "source": "data"}

    # 1a) no state and no country: a name on the city list that has an Indian town is the largest Indian town of that name
    if not country_hint:
        for key in dict.fromkeys((city_raw, _ALIASES.get(full, full))):
            here = _INDEX.get(key)
            if here is None or any(_norm(c["country"]) == "india" for c in here):
                r = _pick_india(key, None, None)
                if r and (here is not None or len(_norm(key)) >= 3):
                    return r
            if here:
                break
    # 1) exact city-name match (first comma-part)
    r = _pick(_INDEX.get(city_raw), country_hint)
    if r:
        return _fin(r, city_raw)
    # 2) whole normalized string as a city name (e.g. "new delhi")
    fa = _ALIASES.get(full, full)
    r = _pick(_INDEX.get(fa), country_hint)
    if r:
        return _fin(r, fa)
    # 3) progressive prefix of the city part ("navi mumbai" -> "navi")
    words = city_raw.split()
    for n in range(len(words), 0, -1):
        k = " ".join(words[:n])
        k = _ALIASES.get(k, k)
        r = _pick(_INDEX.get(k), country_hint)
        if r:
            return _fin(r, k)
    return None
