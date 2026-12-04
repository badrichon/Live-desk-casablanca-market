"""Univers : toutes les actions du marché au comptant de la Bourse de Casablanca (liste officielle relevée sur
casablanca-bourse.com > Market Data > Cours, le 28/11/2026 : ticker -> nom). Les agents analysent la watchlist ;
le radar (tools/screen.py) passe tout l'univers au crible sans modèle pour proposer des candidats.
"""
UNIVERSE = {
    "AFM": "AFMA", "AFI": "Afric Industries", "GAZ": "Afriquia Gaz", "AGM": "AGMA", "AKT": "Akdital",
    "ADI": "Alliances", "ALM": "Aluminium du Maroc", "ARD": "Aradei Capital", "ATL": "AtlantaSanad",
    "ATW": "Attijariwafa Bank", "ATH": "Auto Hall", "NEJ": "Auto Nejma", "BAL": "Balima", "BOA": "Bank of Africa",
    "BCP": "BCP", "BCI": "BMCI", "CRS": "Cartier Saada", "CAP": "Cash Plus", "CDM": "CDM", "CFG": "CFG Bank",
    "CIH": "CIH", "CMA": "Ciments du Maroc", "CMG": "CMGP Group", "COL": "Colorado", "CSR": "Cosumar", "CTM": "CTM",
    "DRI": "Dari Couspate", "DLM": "Delattre Levivier Maroc", "DHO": "Delta Holding", "DIS": "Diac Salaf",
    "DYT": "Disty Technologies", "DWY": "Disway", "ADH": "Douja Prom Addoha", "NKL": "Ennakl", "EQD": "Eqdom",
    "FBR": "Fenie Brossette", "LHM": "Holcim Maroc", "HPS": "HPS", "IBC": "IB Maroc.com", "IMO": "Immorente Invest",
    "INV": "Involys", "IAM": "Maroc Telecom", "JET": "Jet Contractors", "NRJ": "Jet Energy", "LBV": "Label Vie",
    "LPH": "Laprophan", "LES": "Lesieur Cristal", "M2M": "M2M Group", "MOX": "Maghreb Oxygene", "MAB": "Maghrebail",
    "MNG": "Managem", "MLE": "Maroc Leasing", "MDP": "Med Paper", "MIC": "Microdata", "CMT": "Minière Touissit",
    "MUT": "Mutandis", "OUL": "Oulmès", "PRO": "Promopharm", "SRM": "Réalisations Mécaniques", "REB": "Rebab Company",
    "RDS": "Résidences Dar Saada", "RIS": "Risma", "S2M": "S.M Monétique", "SLF": "Salafin", "SAM": "Samir",
    "SAH": "Sanlam Maroc", "GTM": "SGTM", "SMI": "SMI", "SNP": "SNEP", "SBM": "Société des Boissons du Maroc",
    "MSA": "Marsa Maroc", "SID": "Sonasid", "SOT": "Sothema", "SNA": "Stokvis Nord Afrique", "STR": "Stroc Industrie",
    "T2S": "T2S Group Holding", "TQM": "Taqa Morocco", "TGC": "TGCC", "TMA": "TotalEnergies Marketing Maroc",
    "UMR": "Unimer", "VCN": "Vicenne", "WAA": "Wafa Assurance", "ZDJ": "Zellidja",
}


def name(ticker):
    return UNIVERSE.get(ticker.upper(), ticker.upper())
