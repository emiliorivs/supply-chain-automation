# datos/

Put the DataCo CSV here. / Coloca aquí el CSV de DataCo.

1. Download / Descarga: Kaggle, **"DataCo SMART SUPPLY CHAIN FOR BIG DATA ANALYSIS"**
   (search that title on kaggle.com/datasets).
2. From the downloaded ZIP, copy `DataCoSupplyChainDataset.csv` into this folder.
   Del ZIP descargado, copia `DataCoSupplyChainDataset.csv` en esta carpeta.

```
datos/
└── DataCoSupplyChainDataset.csv   (~90 MB, 180,519 rows, 53 columns)
```

The pipeline creates `datos/cache/dataco.parquet` on its first run (a faster copy of the CSV).
It is not versioned and is rebuilt automatically whenever the CSV changes.

El pipeline crea `datos/cache/dataco.parquet` en la primera ejecución (una copia más rápida
del CSV). No se versiona y se regenera sola cuando el CSV cambia.
