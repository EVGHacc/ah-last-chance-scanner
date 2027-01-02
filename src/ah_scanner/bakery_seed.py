"""Eerste beslissingen van de gebruiker: Bakkerij (27-12-2026) en losse producten daarna.

Sleutel = AH-productnummer. Beslissingen in ``bakkerij.json`` op de data-branch gaan hiervoor.
"""

SEED: dict[int, tuple[str, str]] = {
    168249: ("AH Roze koeken", "nee"),
    170056: ("AH Bitterkoeken", "nee"),
    197614: ("Johma Zalm salade", "nee"),
    199399: ("AH Pensee koek", "nee"),
    234736: ("Abdij Speltbroodmix meergranen met gist", "nee"),
    407561: ("Dr. Oetker Basismix biscuittaart", "nee"),
    425912: ("AH Focaccia pepperoni", "nee"),
    455559: ("Koopmans Volkoren brood fijn volkoren", "nee"),
    458903: ("AH Kaiserbroodjes", "ja"),
    485003: ("AH Roomboter cakeplakjes naturel", "nee"),
    487298: ("AH Rond volkoren half", "ja"),
    487301: ("AH Rond volkoren heel", "ja"),
    515766: ("AH Kaasstengel", "ja"),
    515786: ("AH Mix voor hartige taart", "nee"),
    536151: ("AH Eiwitrijke broodjes", "nee"),
    561021: ("AH Vloer waldkorn heel", "ja"),
    578706: ("AH Eierkoeken volkoren", "nee"),
    582212: ("AH Gevouwen flatbread harissa", "nee"),
    590397: ("AH Kipnuggetbroodje", "nee"),
    606046: ("AH Turks broodje", "nee"),
    606074: ("AH Pistache croissant", "nee"),
}
