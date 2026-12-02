"""Validador genérico de tablas: columnas, vacíos, números, fechas, llaves y valores.

Junta todos los problemas con su tabla, columna y filas de ejemplo, en vez de
detenerse en el primero.
"""

import pandas as pd

EJEMPLOS_POR_ERROR = 3


class ValidadorTabla:
    """Acumula los problemas encontrados en una tabla, con su columna y ejemplos."""

    def __init__(self, nombre: str, tabla: pd.DataFrame) -> None:
        """Prepara la validación de una tabla.

        Args:
            nombre: Nombre de la tabla o archivo, para los mensajes.
            tabla: Datos a validar.
        """
        self.nombre = nombre
        self.tabla = tabla
        self.errores: list[str] = []

    def _error(self, columna: str, problema: str, filas: pd.Series | None = None) -> None:
        """Registra un problema, con hasta 3 filas de ejemplo (numeradas como en el archivo).

        Args:
            columna: Columna con el problema.
            problema: Descripción.
            filas: Máscara de las filas con el problema.
        """
        detalle = ""
        if filas is not None:
            indices = filas[filas].index[:EJEMPLOS_POR_ERROR]
            ejemplos = [
                f"fila {indice + 2}: '{self.tabla.at[indice, columna]}'" for indice in indices
            ]
            cantidad = int(filas.sum())
            detalle = (
                f" ({cantidad} {'fila' if cantidad == 1 else 'filas'}; ej. "
                + ", ".join(ejemplos)
                + ")"
            )
        self.errores.append(f"{self.nombre} · columna '{columna}': {problema}{detalle}")

    def columnas(self, requeridas: list[str]) -> bool:
        """Comprueba que existan todas las columnas requeridas.

        Args:
            requeridas: Columnas necesarias.

        Returns:
            True si están todas; si falta alguna, las demás revisiones no tienen sentido.
        """
        faltan = [columna for columna in requeridas if columna not in self.tabla.columns]
        for columna in faltan:
            self.errores.append(f"{self.nombre} · columna '{columna}': no existe en el archivo")
        return not faltan

    def sin_vacios(self, columnas: list[str]) -> None:
        """Comprueba que las columnas no tengan valores vacíos.

        Args:
            columnas: Columnas obligatorias.
        """
        for columna in columnas:
            vacios = self.tabla[columna].isna()
            if vacios.any():
                self._error(columna, "tiene valores vacíos", vacios)

    def numericas(self, columnas: list[str], minimo: float = 0, estricto: bool = False) -> None:
        """Comprueba que las columnas sean numéricas y no bajen del mínimo.

        Args:
            columnas: Columnas a revisar.
            minimo: Valor mínimo permitido.
            estricto: True exige mayor que el mínimo; False, mayor o igual.
        """
        for columna in columnas:
            valores = pd.to_numeric(self.tabla[columna], errors="coerce")
            no_numericos = valores.isna() & self.tabla[columna].notna()
            if no_numericos.any():
                self._error(columna, "tiene valores que no son números", no_numericos)
            fuera = valores <= minimo if estricto else valores < minimo
            if fuera.any():
                signo = ">" if estricto else "≥"
                self._error(
                    columna, f"tiene valores fuera de rango (se esperaba {signo} {minimo})", fuera
                )

    def fechas(
        self,
        columna: str,
        desde: pd.Timestamp,
        hasta: pd.Timestamp,
        formato: str | None = None,
    ) -> pd.Series:
        """Comprueba que las fechas sean válidas y estén dentro del rango.

        Args:
            columna: Columna de fecha.
            desde: Primera fecha válida.
            hasta: Última fecha válida.
            formato: Formato de fecha; None acepta el formato ISO (AAAA-MM-DD).

        Returns:
            Las fechas convertidas (NaT donde no eran válidas), para otras comparaciones.
        """
        convertidas = pd.to_datetime(self.tabla[columna], format=formato, errors="coerce")
        invalidas = convertidas.isna() & self.tabla[columna].notna()
        if invalidas.any():
            self._error(columna, "tiene fechas inválidas", invalidas)
        fuera = (convertidas < desde) | (convertidas > hasta)
        if fuera.any():
            self._error(
                columna,
                f"tiene fechas fuera del rango {desde:%d/%m/%Y} a {hasta:%d/%m/%Y}",
                fuera,
            )
        return convertidas

    def llave_unica(self, columnas: list[str]) -> None:
        """Comprueba que la llave no se repita; los ejemplos muestran la primera columna.

        Args:
            columnas: Columnas que forman la llave.
        """
        duplicadas = self.tabla.duplicated(columnas, keep=False)
        if duplicadas.any():
            self._error(columnas[0], f"la llave {' + '.join(columnas)} se repite", duplicadas)

    def valores_permitidos(self, columna: str, permitidos: set, origen: str) -> None:
        """Comprueba que la columna solo tenga valores de una lista o tabla de referencia.

        Args:
            columna: Columna a revisar.
            permitidos: Valores válidos.
            origen: De dónde salen los valores válidos, para el mensaje.
        """
        fuera = ~self.tabla[columna].isin(permitidos)
        if fuera.any():
            self._error(columna, f"tiene valores que no existen en {origen}", fuera)

    def condicion(self, columna: str, invalidas: pd.Series, problema: str) -> None:
        """Registra un problema de una regla que combina columnas.

        Args:
            columna: Columna principal de la regla.
            invalidas: Máscara de las filas que no cumplen.
            problema: Descripción de la regla incumplida.
        """
        if invalidas.any():
            self._error(columna, problema, invalidas)
