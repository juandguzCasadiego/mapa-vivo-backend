"""Zonas que se analizan y zonas que nunca se deben analizar."""

from dataclasses import dataclass

LADO_GRADOS = 0.2


@dataclass(frozen=True)
class Zona:
    nombre: str
    lon: float
    lat: float

    @property
    def caja(self) -> tuple[float, float, float, float]:
        m = LADO_GRADOS / 2
        return self.lon - m, self.lat - m, self.lon + m, self.lat + m


ZONAS = [
    Zona("Samaniego, Nariño", -77.55, 1.37),
    Zona("Leticia, Amazonas", -69.98, -4.12),
    Zona("San José del Guaviare, Guaviare", -72.60, 2.45),
    Zona("Istmina, Chocó", -76.70, 5.15),
    Zona("Tumaco, Nariño", -78.65, 1.65),
    Zona("Puerto Asís, Putumayo", -76.45, 0.50),
    Zona("Puerto Leguízamo, Putumayo", -74.80, -0.15),
    Zona("Florencia, Caquetá", -75.55, 1.55),
    Zona("Cartagena del Chairá, Caquetá", -74.80, 1.35),
    Zona("Calamar, Guaviare", -72.60, 2.00),
    Zona("Vista Hermosa, Meta", -73.75, 3.05),
    Zona("Puerto Gaitán, Meta", -72.10, 4.30),
    Zona("Cumaribo, Vichada", -69.80, 4.45),
    Zona("Orocué, Casanare", -71.35, 4.80),
    Zona("Tame, Arauca", -71.75, 6.45),
    Zona("Quibdó, Chocó", -76.65, 5.65),
    Zona("El Tambo, Cauca", -76.80, 2.45),
    Zona("Pitalito, Huila", -76.05, 1.85),
    Zona("Campohermoso, Boyacá", -73.15, 5.00),
    Zona("Tierralta, Córdoba", -76.10, 8.10),
    Zona("Uribia, La Guajira", -72.25, 11.75),
    Zona("Puerto Nariño, Amazonas", -70.35, -3.80),
    Zona("Inírida, Guainía", -67.90, 3.85),
    Zona("Mitú, Vaupés", -70.20, 1.25),
    Zona("Pucallpa, Perú", -74.60, -8.40),
    Zona("Baringo, Kenia", 36.00, 0.50),
    Zona("Tamale, Ghana", -0.90, 9.40),
]

# Territorios con pueblos indígenas en aislamiento, o con indicios de ellos. Publicar
# su ubicación los pone en peligro, y en Colombia el Decreto 1232 de 2018 los protege.
# Los rectángulos son amplios a propósito.
PROTEGIDAS = {
    "Río Puré y alrededores": (-71.3, -3.2, -69.2, -1.0),
    "Chiribiquete y alrededores": (-73.9, -1.0, -71.7, 1.6),
    "Valle del Yavarí y frontera con Perú": (-74.2, -8.0, -69.8, -4.4),
    "Sur de Ucayali, Madre de Dios y Acre": (-73.9, -13.0, -68.0, -8.6),
}


def cruza(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def zonas_permitidas(limite: int | None = None) -> list[Zona]:
    """Falla si una zona toca un territorio protegido, para que nadie la agregue sin notarlo."""
    for zona in ZONAS:
        for nombre, caja in PROTEGIDAS.items():
            if cruza(zona.caja, caja):
                raise ValueError(f"{zona.nombre} toca un territorio protegido: {nombre}")
    return ZONAS[:limite] if limite else ZONAS
