"""Official Malaysian JAKIM e-Solat prayer time zones with approximate coordinates for offline calculation fallback."""

from typing import Dict, List, TypedDict


class ZoneInfo(TypedDict):
    code: str
    state: str
    name: str
    lat: float
    lon: float


JAKIM_ZONES: List[ZoneInfo] = [
    # Johor
    {"code": "JHR01", "state": "Johor", "name": "Pulau Aur dan Pulau Pemanggil", "lat": 2.45, "lon": 104.52},
    {"code": "JHR02", "state": "Johor", "name": "Johor Bahru, Kota Tinggi, Mersing, Kulai", "lat": 1.4655, "lon": 103.7578},
    {"code": "JHR03", "state": "Johor", "name": "Kluang, Pontian", "lat": 2.0301, "lon": 103.3185},
    {"code": "JHR04", "state": "Johor", "name": "Batu Pahat, Muar, Segamat, Gemas Johor, Tangkak", "lat": 1.8548, "lon": 102.9325},
    # Wilayah Persekutuan
    {"code": "WLY01", "state": "Wilayah Persekutuan", "name": "Kuala Lumpur, Putrajaya", "lat": 3.1390, "lon": 101.6869},
    {"code": "WLY02", "state": "Wilayah Persekutuan", "name": "Labuan", "lat": 5.2831, "lon": 115.2308},
    # Selangor
    {"code": "SGR01", "state": "Selangor", "name": "Gombak, Petaling, Sepang, Hulu Langat, Hulu Selangor, Shah Alam", "lat": 3.0738, "lon": 101.5183},
    {"code": "SGR02", "state": "Selangor", "name": "Kuala Selangor, Sabak Bernam", "lat": 3.3500, "lon": 101.2500},
    {"code": "SGR03", "state": "Selangor", "name": "Klang, Kuala Langat", "lat": 3.0449, "lon": 101.4456},
    # Melaka & Negeri Sembilan
    {"code": "MLK01", "state": "Melaka", "name": "Seluruh Negeri Melaka", "lat": 2.1896, "lon": 102.2501},
    {"code": "NGS01", "state": "Negeri Sembilan", "name": "Tampin, Jempol", "lat": 2.4701, "lon": 102.2302},
    {"code": "NGS02", "state": "Negeri Sembilan", "name": "Jelebu, Kuala Pilah, Rembau", "lat": 2.7389, "lon": 102.2487},
    {"code": "NGS03", "state": "Negeri Sembilan", "name": "Port Dickson, Seremban", "lat": 2.7258, "lon": 101.9424},
    # Kedah, Perlis, Pulau Pinang, Perak
    {"code": "KDH01", "state": "Kedah", "name": "Kota Setar, Kubang Pasu, Pokok Sena", "lat": 6.1248, "lon": 100.3678},
    {"code": "KDH02", "state": "Kedah", "name": "Kuala Muda, Yan, Pendang", "lat": 5.6470, "lon": 100.4877},
    {"code": "KDH03", "state": "Kedah", "name": "Padang Terap, Sik", "lat": 6.2500, "lon": 100.6200},
    {"code": "KDH04", "state": "Kedah", "name": "Baling", "lat": 5.6764, "lon": 100.9178},
    {"code": "KDH05", "state": "Kedah", "name": "Bandar Baharu, Kulim", "lat": 5.3650, "lon": 100.5618},
    {"code": "KDH06", "state": "Kedah", "name": "Langkawi", "lat": 6.3500, "lon": 99.8000},
    {"code": "KDH07", "state": "Kedah", "name": "Puncak Gunung Jerai", "lat": 5.7873, "lon": 100.4342},
    {"code": "PLS01", "state": "Perlis", "name": "Seluruh Negeri Perlis", "lat": 6.4449, "lon": 100.2048},
    {"code": "PNG01", "state": "Pulau Pinang", "name": "Seluruh Negeri Pulau Pinang", "lat": 5.4141, "lon": 100.3288},
    {"code": "PRK01", "state": "Perak", "name": "Tapah, Slim River, Tanjung Malim", "lat": 4.1976, "lon": 101.2630},
    {"code": "PRK02", "state": "Perak", "name": "Kuala Kangsar, Sg. Siput, Ipoh, Batu Gajah, Kampar", "lat": 4.5975, "lon": 101.0901},
    {"code": "PRK03", "state": "Perak", "name": "Lenggong, Pengkalan Hulu, Grik", "lat": 5.4262, "lon": 101.1260},
    {"code": "PRK04", "state": "Perak", "name": "Temengor, Belum", "lat": 5.5500, "lon": 101.3500},
    {"code": "PRK05", "state": "Perak", "name": "Kg Gajah, Teluk Intan, Bagan Datuk, Seri Iskandar, Lumut, Sitiawan", "lat": 4.2105, "lon": 100.7000},
    {"code": "PRK06", "state": "Perak", "name": "Selama, Taiping, Bagan Serai, Parit Buntar", "lat": 4.8500, "lon": 100.7333},
    {"code": "PRK07", "state": "Perak", "name": "Bukit Larut", "lat": 4.8617, "lon": 100.7931},
    # Pantai Timur (Pahang, Terengganu, Kelantan)
    {"code": "PHG01", "state": "Pahang", "name": "Pulau Tioman", "lat": 2.7902, "lon": 104.1698},
    {"code": "PHG02", "state": "Pahang", "name": "Kuantan, Pekan, Rompin, Muadzam Shah", "lat": 3.8077, "lon": 103.3260},
    {"code": "PHG03", "state": "Pahang", "name": "Jerantut, Temerloh, Maran, Bera, Chenor, Jengka", "lat": 3.4506, "lon": 102.4176},
    {"code": "PHG04", "state": "Pahang", "name": "Bentong, Lipis, Raub", "lat": 3.5223, "lon": 101.9087},
    {"code": "PHG05", "state": "Pahang", "name": "Genting Sempah, Janda Baik, Bukit Tinggi", "lat": 3.3500, "lon": 101.8500},
    {"code": "PHG06", "state": "Pahang", "name": "Cameron Highlands, Genting Highlands, Bukit Fraser", "lat": 4.4721, "lon": 101.3801},
    {"code": "TRG01", "state": "Terengganu", "name": "Kuala Terengganu, Marang, Kuala Nerus", "lat": 5.3117, "lon": 103.1324},
    {"code": "TRG02", "state": "Terengganu", "name": "Besut, Setiu", "lat": 5.8333, "lon": 102.5500},
    {"code": "TRG03", "state": "Terengganu", "name": "Hulu Terengganu", "lat": 5.0700, "lon": 103.0100},
    {"code": "TRG04", "state": "Terengganu", "name": "Dungun, Kemaman", "lat": 4.7500, "lon": 103.4200},
    {"code": "KTN01", "state": "Kelantan", "name": "Bachok, Kota Bharu, Machang, Pasir Mas, Pasir Puteh, Tanah Merah, Tumpat", "lat": 6.1254, "lon": 102.2381},
    {"code": "KTN02", "state": "Kelantan", "name": "Gua Musang, Jeli, Lojing", "lat": 4.8823, "lon": 101.9644},
    # Sabah & Sarawak
    {"code": "SBH01", "state": "Sabah", "name": "Bahagian Sandakan (Timur), Bukit Garam, Semawang, Temanggong, Tambisan", "lat": 5.8402, "lon": 118.1179},
    {"code": "SBH04", "state": "Sabah", "name": "Bahagian Tawau (Barat), Lahad Datu, Silabukan, Kunak, Sahabat, Semporna", "lat": 4.2447, "lon": 117.8912},
    {"code": "SBH07", "state": "Sabah", "name": "Bahagian Pantai Barat (Kota Kinabalu, Ranau, Kota Belud, Tuaran, Penampang, Papar)", "lat": 5.9804, "lon": 116.0735},
    {"code": "SWK08", "state": "Sarawak", "name": "Kuching, Bau, Lundu, Samarahan", "lat": 1.5533, "lon": 110.3592},
    {"code": "SWK02", "state": "Sarawak", "name": "Miri, Niah, Bekenu, Sibuti, Marudi", "lat": 4.3995, "lon": 113.9914},
    {"code": "SWK06", "state": "Sarawak", "name": "Sibu, Mukah, Dalat, Song, Igan, Oya, Balingian, Kanowit, Kapit", "lat": 2.2873, "lon": 111.8305},
]

ZONES_BY_CODE: Dict[str, ZoneInfo] = {z["code"]: z for z in JAKIM_ZONES}


def get_zone(code: str) -> ZoneInfo:
    return ZONES_BY_CODE.get(code.upper(), ZONES_BY_CODE["JHR02"])
