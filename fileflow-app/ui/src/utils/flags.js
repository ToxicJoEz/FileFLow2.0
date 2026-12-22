const COUNTRY_FLAGS = {
  "united states": "🇺🇸", "usa": "🇺🇸", "us": "🇺🇸",
  "united kingdom": "🇬🇧", "uk": "🇬🇧", "great britain": "🇬🇧", "england": "🏴󠁧󠁢󠁥󠁮󠁧󠁿",
  "canada": "🇨🇦", "ca": "🇨🇦",
  "australia": "🇦🇺", "au": "🇦🇺",
  "germany": "🇩🇪", "de": "🇩🇪", "deutschland": "🇩🇪",
  "france": "🇫🇷", "fr": "🇫🇷",
  "italy": "🇮🇹", "it": "🇮🇹", "italia": "🇮🇹",
  "spain": "🇪🇸", "es": "🇪🇸", "españa": "🇪🇸",
  "japan": "🇯🇵", "jp": "🇯🇵", "nippon": "🇯🇵",
  "china": "🇨🇳", "cn": "🇨🇳",
  "india": "🇮🇳", "in": "🇮🇳",
  "brazil": "🇧🇷", "br": "🇧🇷", "brasil": "🇧🇷",
  "mexico": "🇲🇽", "mx": "🇲🇽",
  "russia": "🇷🇺", "ru": "🇷🇺",
  "south korea": "🇰🇷", "kr": "🇰🇷", "korea": "🇰🇷",
  "netherlands": "🇳🇱", "nl": "🇳🇱", "holland": "🇳🇱",
  "switzerland": "🇨🇭", "ch": "🇨🇭",
  "sweden": "🇸🇪", "se": "🇸🇪",
  "norway": "🇳🇴", "no": "🇳🇴",
  "denmark": "🇩🇰", "dk": "🇩🇰",
  "finland": "🇫🇮", "fi": "🇫🇮",
  "argentina": "🇦🇷", "ar": "🇦🇷",
  "chile": "🇨🇱", "cl": "🇨🇱",
  "colombia": "🇨🇴", "co": "🇨🇴",
  "peru": "🇵🇪", "pe": "🇵🇪",
  "south africa": "🇿🇦", "za": "🇿🇦",
  "egypt": "🇪🇬", "eg": "🇪🇬",
  "nigeria": "🇳🇬", "ng": "🇳🇬",
  "kenya": "🇰🇪", "ke": "🇰🇪",
  "saudi arabia": "🇸🇦", "sa": "🇸🇦",
  "uae": "🇦🇪", "united arab emirates": "🇦🇪",
  "turkey": "🇹🇷", "tr": "🇹🇷", "türkiye": "🇹🇷",
  "israel": "🇮🇱", "il": "🇮🇱",
  "poland": "🇵🇱", "pl": "🇵🇱",
  "ukraine": "🇺🇦", "ua": "🇺🇦",
  "ireland": "🇮🇪", "ie": "🇮🇪",
  "new zealand": "🇳🇿", "nz": "🇳🇿",
  "singapore": "🇸🇬", "sg": "🇸🇬",
  "malaysia": "🇲🇾", "my": "🇲🇾",
  "indonesia": "🇮🇩", "id": "🇮🇩",
  "philippines": "🇵🇭", "ph": "🇵🇭",
  "vietnam": "🇻🇳", "vn": "🇻🇳",
  "thailand": "🇹🇭", "th": "🇹🇭",
  "pakistan": "🇵🇰", "pk": "🇵🇰",
  "bangladesh": "🇧🇩", "bd": "🇧🇩",
  "iran": "🇮🇷", "ir": "🇮🇷",
  "iraq": "🇮🇶", "iq": "🇮🇶",
  "morocco": "🇲🇦", "ma": "🇲🇦",
  "algeria": "🇩🇿", "dz": "🇩🇿",
  "greece": "🇬🇷", "gr": "🇬🇷",
  "portugal": "🇵🇹", "pt": "🇵🇹",
  "austria": "🇦🇹", "at": "🇦🇹",
  "belgium": "🇧🇪", "be": "🇧🇪",
  "czech republic": "🇨🇿", "czechia": "🇨🇿", "cz": "🇨🇿",
  "hungary": "🇭🇺", "hu": "🇭🇺",
  "romania": "🇷🇴", "ro": "🇷🇴",
  "bulgaria": "🇧🇬", "bg": "🇧🇬",
  "serbia": "🇷🇸", "rs": "🇷🇸",
  "croatia": "🇭🇷", "hr": "🇭🇷",
  "slovakia": "🇸🇰", "sk": "🇸🇰"
};

export function getFlagFromLocation(location) {
  if (!location) return null;
  const parts = location.split(',').map(p => p.trim().toLowerCase());
  // Check the last part first (usually the country, e.g. "Paris, France")
  for (let i = parts.length - 1; i >= 0; i--) {
    if (COUNTRY_FLAGS[parts[i]]) {
      return COUNTRY_FLAGS[parts[i]];
    }
  }
  // Try matching any part of the string
  const locLower = location.toLowerCase();
  for (const [key, emoji] of Object.entries(COUNTRY_FLAGS)) {
    if (locLower.includes(key)) {
      return emoji;
    }
  }
  return null;
}
