"""Major cities per country, so a country-wide hunt covers real places instead of one vague search."""

_RAW = """
India: Mumbai, Delhi, Bengaluru, Hyderabad, Ahmedabad, Chennai, Kolkata, Pune, Surat, Jaipur, Lucknow, Kanpur, Nagpur, Indore, Thane, Bhopal, Visakhapatnam, Vadodara, Ludhiana, Nashik, Rajkot, Coimbatore, Kochi, Chandigarh, Gurugram, Noida
United States: New York, Los Angeles, Chicago, Houston, Phoenix, Philadelphia, San Antonio, San Diego, Dallas, Austin, Jacksonville, Columbus, Charlotte, Indianapolis, San Francisco, Seattle, Denver, Nashville, Boston, Portland, Las Vegas, Miami, Atlanta, Minneapolis, Tampa, Detroit
United Kingdom: London, Birmingham, Manchester, Leeds, Glasgow, Liverpool, Bristol, Sheffield, Edinburgh, Leicester, Cardiff, Nottingham, Newcastle upon Tyne, Belfast, Brighton
Canada: Toronto, Montreal, Vancouver, Calgary, Edmonton, Ottawa, Winnipeg, Quebec City, Hamilton, Halifax, Victoria, London Ontario
Australia: Sydney, Melbourne, Brisbane, Perth, Adelaide, Gold Coast, Canberra, Newcastle, Hobart, Geelong
United Arab Emirates: Dubai, Abu Dhabi, Sharjah, Ajman, Ras Al Khaimah, Al Ain
Germany: Berlin, Hamburg, Munich, Cologne, Frankfurt, Stuttgart, Düsseldorf, Leipzig, Dortmund, Essen, Bremen, Dresden, Hanover, Nuremberg
France: Paris, Marseille, Lyon, Toulouse, Nice, Nantes, Montpellier, Strasbourg, Bordeaux, Lille
Spain: Madrid, Barcelona, Valencia, Seville, Zaragoza, Málaga, Murcia, Palma, Bilbao, Alicante
Italy: Rome, Milan, Naples, Turin, Palermo, Genoa, Bologna, Florence, Bari, Verona
Netherlands: Amsterdam, Rotterdam, The Hague, Utrecht, Eindhoven, Groningen, Tilburg
Belgium: Brussels, Antwerp, Ghent, Charleroi, Liège
Switzerland: Zurich, Geneva, Basel, Lausanne, Bern
Austria: Vienna, Graz, Linz, Salzburg, Innsbruck
Ireland: Dublin, Cork, Limerick, Galway, Waterford
Portugal: Lisbon, Porto, Braga, Coimbra, Faro
Poland: Warsaw, Kraków, Łódź, Wrocław, Poznań, Gdańsk
Sweden: Stockholm, Gothenburg, Malmö, Uppsala
Norway: Oslo, Bergen, Trondheim, Stavanger
Denmark: Copenhagen, Aarhus, Odense, Aalborg
Finland: Helsinki, Espoo, Tampere, Turku
Greece: Athens, Thessaloniki, Patras, Heraklion
Turkey: Istanbul, Ankara, Izmir, Bursa, Antalya
Singapore: Singapore
Malaysia: Kuala Lumpur, George Town, Johor Bahru, Ipoh, Kota Kinabalu
Indonesia: Jakarta, Surabaya, Bandung, Medan, Denpasar, Semarang
Philippines: Manila, Quezon City, Cebu City, Davao City, Makati
Thailand: Bangkok, Chiang Mai, Phuket, Pattaya
Vietnam: Ho Chi Minh City, Hanoi, Da Nang, Hai Phong
Japan: Tokyo, Osaka, Nagoya, Yokohama, Sapporo, Fukuoka, Kyoto
South Korea: Seoul, Busan, Incheon, Daegu
Hong Kong: Hong Kong
New Zealand: Auckland, Wellington, Christchurch, Hamilton, Tauranga
South Africa: Johannesburg, Cape Town, Durban, Pretoria, Gqeberha
Nigeria: Lagos, Abuja, Port Harcourt, Ibadan, Kano
Kenya: Nairobi, Mombasa, Kisumu, Nakuru
Ghana: Accra, Kumasi, Takoradi
Egypt: Cairo, Alexandria, Giza
Morocco: Casablanca, Rabat, Marrakesh, Tangier
Saudi Arabia: Riyadh, Jeddah, Dammam, Mecca, Medina
Qatar: Doha
Kuwait: Kuwait City
Oman: Muscat, Salalah
Bahrain: Manama
Israel: Tel Aviv, Jerusalem, Haifa
Pakistan: Karachi, Lahore, Islamabad, Rawalpindi, Faisalabad
Bangladesh: Dhaka, Chittagong, Sylhet
Sri Lanka: Colombo, Kandy, Galle
Nepal: Kathmandu, Pokhara
Brazil: São Paulo, Rio de Janeiro, Brasília, Belo Horizonte, Curitiba, Porto Alegre, Salvador, Fortaleza
Mexico: Mexico City, Guadalajara, Monterrey, Puebla, Tijuana, Cancún, Querétaro
Argentina: Buenos Aires, Córdoba, Rosario, Mendoza
Chile: Santiago, Valparaíso, Concepción
Colombia: Bogotá, Medellín, Cali, Barranquilla
Peru: Lima, Arequipa, Trujillo
"""

CITIES: dict[str, list[str]] = {}
for _line in _RAW.strip().splitlines():
    _c, _v = _line.split(":", 1)
    CITIES[_c.strip()] = [x.strip() for x in _v.split(",")]


def places_for(locations: list[str], countries: list[str]) -> list[dict]:
    """
    Expand the user's targeting into searchable places, interleaved so every country gets a turn.
    Specific locations win: "Pune" + "India" searches Pune only.
    """
    countries = [c.strip() for c in countries if c and c.strip()]
    locations = [l.strip() for l in locations if l and l.strip()]
    if locations:
        country = countries[0] if len(countries) == 1 else ""
        return [{"place": l, "country": country,
                 "query": f"{l}, {country}" if country and country.lower() not in l.lower() else l} for l in locations]
    if not countries:
        return []
    lists = [[{"place": city, "country": c, "query": f"{city}, {c}" if city != c else c}
              for city in CITIES.get(c, [c])] for c in countries]
    out = []
    for i in range(max(len(l) for l in lists)):
        out += [l[i] for l in lists if i < len(l)]
    return out
