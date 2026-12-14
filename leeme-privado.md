# Pulsar (privado)

Este repositorio es tuyo y es privado: aquí viven tus datos de Pulsar.

* Rama `datos`: lo que muestra la app (tus perfiles y gráficos ya calculados).
* Release `almacen`: tus bases de datos y la sesión de Garmin, cifradas con tu llave.
* Secreto `PULSAR_CLAVE`: tu llave privada. La creó la página en tu navegador y solo la lee GitHub Actions.
* `.github/workflows/pulsar.yml`: el servidor de Pulsar. Varias veces al día trae lo nuevo de Garmin con el
  código público de `therakkata59-creator/pulsar` (rama `codigo`).

Para dejar de usar Pulsar basta con borrar este repositorio.

Escrito por Matías Hernán
