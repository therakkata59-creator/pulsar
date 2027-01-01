# Pulsar

**Tu forma, latido a latido.** Pulsar baja tus datos de Garmin a este computador y te muestra
cómo estás **hoy** comparado con **tu propia historia**: Fitness, Fatiga, Frescura, tu nivel como
corredor y hacia dónde va tu entrenamiento. Usa fórmulas publicadas y verificables en vez de
números de caja negra: la carga sigue el modelo de Banister, y la eficiencia es un diseño propio.

Puedes tener varias cuentas de Garmin (la tuya, la de tu pareja, la de un alumno...) y pasar de
una a otra sin volver a iniciar sesión.

## Abrir la app

Haz **doble clic en `pulsar.cmd`** (o escribe `.\pulsar.cmd` en PowerShell, dentro de esta carpeta).

- Se abre una ventana propia de Pulsar (Edge o Chrome en modo app) y una consola negra que hay
  que **dejar abierta** mientras la usas. Para salir, cierra la consola.
- Necesitas [uv](https://docs.astral.sh/uv/). La primera vez crea solo el entorno de Python, fuera
  de OneDrive (`%USERPROFILE%\.venvs\pulsar`).
- Si Pulsar ya está abierto, otro doble clic solo abre una ventana más de la misma app; no inicia una segunda copia.

### Agregar una cuenta

1. Escribe el email y la contraseña de Garmin Connect y pulsa **Conectar con Garmin**.
2. Si tu cuenta tiene verificación en dos pasos, Garmin te manda un código: escríbelo y listo.
3. Pulsar crea el perfil con tu nombre de Garmin y descarga todo tu historial (la primera vez
   tarda varios minutos; la barra muestra el avance).

**La contraseña no se guarda.** Se usa una sola vez para que Garmin le dé a Pulsar un permiso de
acceso (un token) que queda en `%USERPROFILE%\.pulsar\sesiones\<perfil>`, fuera de OneDrive.

### Usarla día a día

La app está ordenada en pestañas (abajo en el teléfono, arriba en el PC). Cada una aparece solo si hay datos:

| Pestaña | Qué tiene |
|---|---|
| **Hoy** | Qué te conviene hoy, tus números con su gráfico (Fitness, Fatiga, Frescura, Fuerza, Fase), cómo te fue y tu semana. Al deslizar el dedo sobre uno de esos gráficos, el número pasa a ser el de ese día; al tocarlo se abre completo. |
| **Gimnasio** | Tu próxima sesión, entrenar anotando cada serie, tu progreso y tus ajustes. Con o sin Hevy. |
| **Recuperación** | De un vistazo, en una pantalla: si algo cambió en tu cuerpo; tu noche, con sus fases y lo que te faltó dormir; y tu VFC, pulso en reposo, respiración, temperatura de la piel (si tu reloj la mide) y estrés, cada uno con su rango. Al tocar uno se abre su detalle. Debajo, el sueño que te falta, qué tan regulares son tus horarios y tu diario. |
| **Correr** (o **Cardio**, si casi no corres) | Tu plan para una carrera, tu semana, la intensidad y cómo vas al correr. En Cardio, los minutos que llevas de los 150 de la semana y cómo llegar. |
| **Más** | Tu año, tu salud a largo plazo, la comparación con Garmin, cómo se calcula todo, los datos en tablas y el tema claro u oscuro. |

En **Hoy** hay una sola respuesta arriba: qué te toca. Si corres, los kilómetros en grande y el pulso que tienes que mantener (o la forma de la sesión, si tiene tramos rápidos), con «Cambiar de día» y «Hoy no
puedo»; si toca gimnasio, las imágenes de tus ejercicios; con las dos cosas, el gimnasio va en una línea al final. La víspera de tu carrera, ese día y el siguiente no se ofrecen pesas. Si amaneces sin recuperarte o con fiebre, primero va eso (`hoy.py`). Si ya entrenaste, arriba va cómo te fue y después, qué viene mañana.
Debajo, cada tarjeta muestra uno de tus números con su gráfico de las últimas 6 semanas; al tocarla se abre ahí mismo la explicación. Cuáles ves depende de lo que entrenaste las últimas 12 semanas (6 sesiones
de fuerza o más; 4 salidas a correr o más):

- **Cuerpo.** Tu sueño de anoche, tu VFC y tu pulso en reposo. Una noche solo cuenta como mala si fue peor que las tuyas de siempre; el
  sueño que te falta en la semana está en Recuperación y no cambia el consejo de hoy.
- **Fatiga** y **Frescura.** Cuánto te pesa lo que entrenaste estos días. Miran solo tu entrenamiento, no cómo dormiste. Cambian
  hora a hora: mejoran mientras descansas, también de noche, y empeoran al entrenar. Al tocar Frescura ves qué la movió hoy. La Fatiga va
  sobre **tu franja**, lo que tu cuerpo ya aguanta según tu Fitness: es la idea de la carga aguda de Garmin, pero contando el gimnasio.
  Al tocarla ves dónde quedarías con cada sesión de las que sueles hacer.
- **Te conviene entrenar.** Los grupos musculares que más lo necesitan. La rutina la eliges tú.
- **Fuerza.** Cómo cambia tu 1RM estimado en 6 semanas, con Hevy. Solo dice que sube o baja si el cambio es más grande que lo que tus sesiones varían de un
  día a otro. Si entrenas en varios gimnasios, los kilos de uno nunca se comparan con los
  de otro: termina el nombre de cada rutina con el gimnasio, como «Tirón (Centro)», y Pulsar lo reconoce. Sin Hevy, tus sesiones por semana
  según el reloj. La página no te recuerda que falta: si algún día quieres usarlo, está en el menú **⋯**.
- **Fitness** y **Fase.** Tu forma física y hacia dónde va: si estás construyéndola, manteniéndola o perdiéndola. Cada tarjeta se abre al tocarla y muestra su gráfico completo, con el período que elijas.
- **Al correr**, **Puedes correr** y **Tu carrera.** Si corres mejor que hace unas semanas, hasta cuánto alargar una salida y cuánto falta.

Otras cosas que conviene conocer:

- **Tu plan de carrera** (en Correr o Cardio, y la sesión del día en Hoy). Dices la fecha, la distancia, los días que puedes correr y, si quieres, el
  tiempo. Pulsar compara esa meta con tu historial: te dice si es razonable y propone otra si no lo es, pero puedes seguir con la tuya. El plan sube de a
  poco desde lo que corres hoy y termina con la puesta a punto. Cada sesión se puede mandar a tu Garmin, de a una o todas: quedan en su día del
  calendario y el reloj las recibe al sincronizar.
- **Usar un plan que ya tienes en Garmin.** Si en tu calendario hay entrenamientos de correr hechos por otra persona, Pulsar los muestra por semana para que
  marques los de tu carrera: semanas completas o uno por uno. Señala los que no son del mismo plan, reconoce lo que ya corriste y sigue desde ahí, con su
  opinión del plan y los mismos cambios de abajo. Los originales no se modifican ni se borran: si aceptas un cambio, ese día entra una copia ajustada, y si
  quitas el plan vuelven a su lugar.
- **En qué se basa tu plan.** En tu historia: tus mejores tramos, cuánto vienes mejorando, tu mejor forma del año, los kilómetros que ya aguantaste, tu ritmo
  real cuando corres suave y los días en que haces pierna en el gimnasio. El plan lo muestra con números y con un gráfico de tu camino a la meta.
- **Cómo te salió cada sesión.** Después de correr, compara cada tramo rápido con lo que pedía el plan y cada salida suave con tu pulso. Si algo no salió,
  lo dice en Hoy: qué pasó (también las series que faltaron), por qué pudo ser según tus datos y qué hacer ahora. Si el ritmo pedía más de lo que hoy
  puedes, ofrece bajarlo con un botón y se puede deshacer. Si ese día Pulsar te pedía ir suave y le hiciste caso, la sesión cuenta como cumplida. Al día
  siguiente la explicación sigue abierta, debajo de lo que toca.
- **Cambios en tu plan.** Solo cuando hace falta: amaneciste sin recuperarte y hoy toca algo exigente, llevas días sin correr o acumulas mucha carga y además
  hay otra señal de cansancio (si es solo la que trae tu plan, sigue). También si te saltaste una sesión clave hace uno o dos días, la propone en un día
  suave de los próximos, y si por eso tu próxima larga quedó grande, la acorta;
  si mejoras: una carrera o un tramo mejor que lo previsto, o dos sesiones rápidas que te quedaron cortas, suben los ritmos; si te cuestan, bajan. Te
  explica por qué y tú decides; si la sesión ya estaba en el reloj, se actualiza la misma. Después de una pausa eliges: rehacer el plan desde
  hoy, volver con dos semanas más suaves y seguir el plan, o dejarlo como está.
- **Unilaterales y saltos de peso** (Gimnasio → Ajustes, dentro de cada ejercicio y en el menú «⋯» mientras entrenas). Marcas lo que haces de un lado a la vez
  y si en mancuernas anotas la suma de las dos: Pulsar dice cuánto va en cada lado y convierte, solo para calcular, lo que tenías anotado con el doble de
  repeticiones. También dices de a cuánto sube cada máquina en cada gimnasio, o los pesos que hay, y nunca te toca uno que no existe (`pesos.py`). La hoja muestra cómo se cuenta lo que anotabas
  antes, en cada gimnasio, y con «Corregir» lo cambias cuando quieras.
- **Los pesos de cada máquina** (en la misma hoja). Parte con los que ya usaste en ese gimnasio; con «+ Más liviano» y «+ Más pesado» agregas los demás. Aparte van los pesos intermedios (2,3 o 5 kilos), que se
  suman a cualquier disco. El salto que dices es un punto de
  partida: si anotas otro peso, Pulsar lo aprende.
- **Mancuernas y poleas, una sola vez.** En cada gimnasio, todas las mancuernas comparten sus pesos y todas las poleas (la torre, no las máquinas con
  cable) los suyos: «Todas las poleas» cambia los de todas y «Solo este» deja pesos propios en un ejercicio. En las máquinas, «Copiar de otro» y
  «Copiar a otros» llevan los discos y los intermedios de una a varias de una vez.
- **Tengo una molestia** (Gimnasio → Entrenar, dentro de tu próxima rutina). Tocas dónde molesta, de qué lado y cuánto de 0 a 10. Solo los ejercicios que cargan esa zona bajan al 50, 60, 70, 80 o 90% de tu
  peso, o descansan, en Pulsar y en Hevy; los demás siguen igual. Después de entrenar y a la mañana siguiente dices cómo estuvo, y con eso subes, te quedas o bajas un paso. Cada ejercicio se puede dejar igual o
  pausar. Lo que levantas cuidándote no cuenta para tu fuerza, y al volver partes de tu peso de antes. No es un diagnóstico (`molestia.py`, `web/molestia.js`).
  Lo que anotas de cada sesión queda siempre a la vista en Hoy («Cómo te fue»), en la tarjeta de la zona y en su hoja, y ahí mismo se pone o se corrige; igual en Correr.
- **La rodilla, punto por punto** (en la misma hoja, en Gimnasio y en Correr). En un dibujo de la rodilla, de frente y por atrás, tocas dónde duele: justo sobre o bajo la rótula, alrededor, por fuera, por dentro o por atrás; puede ser más
  de uno. Según el punto cambian qué ejercicios bajan y cuánto, hasta dónde doblarla (60°, 90° o como siempre, con un dibujo), qué cuidar en cada ejercicio y cuándo consultar; si duele alrededor de la rótula o por fuera, suma uno de cadera a
  esa sesión. Al correr cambian los consejos. El punto se puede corregir después (`rodilla.py`, `web/rodilla.js`).
- **Plan para el tendón de la rodilla** (en la misma hoja, si duele hace meses justo bajo o sobre la rótula). Son 4 etapas: aguantar el peso sin mover (5 × 45 s), peso lento (3 segundos al bajar y 3 al subir, de 4 × 15 a 4 × 8), saltos de
  a poco (de 3 × 10 a 6 × 10, se pueden apagar) y tu rutina de siempre con un ejercicio que sigue lento. Pulsar elige qué ejercicios de tu rutina van lentos, deja los demás de rodilla para el final y suma los saltos cuando tocan, en Pulsar
  y en Hevy. Se sube con dos sesiones buenas y unos días mínimos; para pasar de etapa pregunta cuánto molesta una sentadilla a una pierna, y con 3 o menos pasas. Con 6 o más, o si amanece peor, vuelves un escalón. Puedes cambiar de etapa a mano
  o volver a solo bajar el peso. No es un diagnóstico (`tendon.py`).
- **Piloto automático** (Gimnasio → Entrenar; necesita tu llave de Hevy). Tu próxima rutina va en una sola tarjeta: cuál es, si ya está en Hevy, qué pesos cambian y por qué. Encendido (parte apagado), queda lista en Hevy sin abrir
  Pulsar, en cada gimnasio, y se pone al día cuando algo cambia; apagado, la mandas con «Mandar a Hevy». La que sigue está sola en la carpeta «Hoy» de Hevy, una por gimnasio. Si un ejercicio no sube hace semanas, propone otro de la misma parte del músculo: eso lo decides tú (`piloto.py`).
- **Foco de fuerza** (Gimnasio → Ajustes). Eliges un ejercicio grande (un press, un remo, una sentadilla, un peso muerto…), de 1 a 3 días por semana y 6, 8 o 12 semanas. Esos días va primero: un día
  pesado (una serie de 5, 4 o 3 a la que le sobran 2 y dos más livianas) y uno liviano. Sale un ejercicio parecido para que no sumes series de más; lo demás de tu rutina sigue igual. Hay una semana
  suave, una prueba al final y, en Progreso, cuánto subiste con los kilos que de verdad levantaste y, punteado, lo que viene si subes a un ritmo normal (cerca de 1% por semana, la mitad si repites el mismo ejercicio). Si cuidas una zona que ese ejercicio carga, queda en pausa. Cada regla y su estudio están en
  «Cómo se calcula» (`fuerza.py`, `fuerza_vista.py`, `web/fuerza.js`).
- **La historia de cada ejercicio** (Gimnasio → Progreso → Ejercicio por ejercicio). Al tocar uno ves tu mejor serie de cada sesión del último año, con los kilos y las repeticiones que hiciste,
  o serie por serie, con las que llegaron al fallo en otro color. Cada gimnasio va aparte y las semanas de descarga salen señaladas. Debajo, **Tus récords** los junta mes a mes
  (`historia.py`, `web/historia.js`).
- **Lo que te hace rendir** (Gimnasio → Progreso). Busca en tus entrenamientos y noches qué mueve tu fuerza: la hora, partir al fallo, el sueño, el descanso. Solo muestra lo que es claro
  y también dice lo que no se nota. Si de noche rindes menos, lo descuenta al comparar tus sesiones (`rendir.py`).
- **Prueba de 4 semanas** (Gimnasio → Progreso). Una semana de una forma y la siguiente de la otra, para saber si te conviene partir al fallo o acostarte antes. Al final dice qué ganó,
  o si dio lo mismo (`prueba.py`).
- **Calentamiento**: dos series en el primer ejercicio con peso de cada músculo. No cuentan en la duración de la sesión.
- **Correr sin un plan.** Tu semana (kilómetros, cómo repartir lo que falta y tus mejores tiempos) y tu avance (ritmos y salidas más largas), en una sola pantalla. La meta es lo que tú ya corres. Si vuelves de
  dos semanas o más sin correr, parte en el 60% y sube como mucho un 30% por semana; después de una carrera, con un resfrío o con una molestia, no hay meta.
- **Correr, en ventanas.** Arriba, tu carrera y los días que faltan; debajo, *Semana* (cuánto llevas y cada salida en una línea, con la de hoy destacada:
  cabe en una pantalla), *Por km* (tus últimas 14 salidas a fondo: un anillo con cada kilómetro calificado; la curva de tu ritmo, tu pulso y el terreno con lo que pasó escrito encima o, si eran series de tu plan, la huella de cada tramo contra lo que pedía; qué pasó y qué hacer la próxima vez; el ritmo, el pulso, la cadencia, la zancada, el contacto con el suelo, el rebote y el desnivel de cada kilómetro, y cómo partiste contra cómo terminaste. Las pausas no cuentan como ir lento, y los estudios de cada regla están en «Cómo se calcula»; no aparece si lo tuyo es el cardio de gimnasio),
  *Avance* (tu meta, cómo llegas a la carrera, el día de la carrera, tu mejor tiempo en esa distancia, tus ritmos, tus salidas largas y, guardado, lo más técnico), *Datos* (cuánto y qué tan fuerte entrenas) y *Ajustes* (reloj, «No me siento bien», cambiar o quitar el plan).
  Si saliste a correr hace poco, *Semana* lo resume arriba en un renglón: al tocarlo se abre entero ahí mismo y, al tocar otra vez el círculo, se cierra.
- **Mandar solas al reloj** (en Correr → Ajustes, apagado de partida). Encendido, las sesiones de las próximas 2 semanas quedan en tu Garmin y se ponen
  al día solas en cada actualización y cada vez que cambias algo del plan. Apagado, nada llega a tu Garmin sin que lo pidas.
- **Tu gimnasio en el calendario de correr.** Cada semana del plan muestra también tus días de gimnasio: los que hiciste y, si planificaste tu semana
  de gimnasio, los que vienen.
- **Tú mueves tus sesiones.** En cada sesión que falta: «Cambiar de día» (hasta una semana antes o después, en un día sin otra salida; avisa si
  queda pegada a otra exigente o al día después de pierna) y «No puedo hacerla» (si es clave, pasa a un día suave cercano; si no, se saca).
  Lo que ya estaba en tu reloj cambia también allá.
- **Tengo una molestia, al correr** (Correr → Semana, con o sin plan). Tocas dónde molesta, de qué lado y cuánto. Tus próximas salidas pasan a trote y caminata (2 y 2 minutos, 4 y 2, 6 y 1, 9 y 1), después todo suave y, al
  final, tu plan completo. Tras cada salida y a la mañana siguiente dices cómo estuvo, y con eso subes, te quedas o bajas un paso. Se ve cuándo vuelves si todo va bien, y tu reloj te guía con los tramos. Al cerrarla, tu plan
  queda como estaba. En la canilla los límites son más estrictos. No es un diagnóstico (`trote.py`, `web/molestia.js`).
- **Con un resfrío** (en la misma hoja de «Tengo una molestia», en Gimnasio y en Correr). Con nariz o garganta sigues con el 80% de tu peso y una serie menos, o con trotes suaves de 30 min o menos,
  mientras dure. Con fiebre, pecho, dolor de cuerpo o de cabeza fuerte, o mucho cansancio, descansas hasta pasar un día entero sin eso y vuelves de a poco: 3 días al 60% y el resto de la semana al 80%. Cada día te pregunta cómo sigues,
  con un toque. Con un plan de carrera baja tus salidas, también en el reloj, igual que «No me siento bien». Es uno solo para las dos partes, y no cuenta como perder fuerza.
- **No me siento bien.** Dices qué tienes (cansancio, resfrío o fiebre), por cuántos días (3 a 14), cuánto bajar y cómo volver
  (en dos semanas, en una o al tiro). Pulsar baja esos días, prepara la vuelta y, mientras tanto, no te propone otros cambios. Con «Ya me siento
  bien» empiezas la vuelta desde hoy. Trae una guía práctica para saber cuándo correr y cuándo no; no es un diagnóstico.
- **Planes sin carrera.** Al armar el plan eliges qué quieres: una carrera, bajar tu tiempo en 5 o 10 km (termina en una prueba contra el reloj),
  mantenerte (los mismos kilómetros cada semana) o volver a correr (trote y caminata, todo suave, subiendo de a poco). Sin carrera eliges las
  semanas y el plan termina el domingo de la última.
- **Cómo llegas a tu carrera.** Tu Fitness desde hoy hasta ese día, si cumples lo que queda del plan, y con qué Frescura amaneces.
- **El día de la carrera.** Eliges tu tiempo y ves el camino con tus ritmos, en cuánto pasar por cada marca y cuándo tomar cada gel (tú decides cada cuántos
  minutos). Se guarda como imagen para llevarlo contigo. La última semana aparece primero, en *Semana*.
- **¿Y si paro unos días?** Al tocar *Fitness*, en Hoy, escribes cuántos días quieres parar y ves cómo quedarías si sigues igual, haces la mitad o paras.
- **Carrera de preparación.** En un plan de carrera puedes agregar una más corta, desde una semana desde hoy y hasta dos antes de la tuya: los dos
  días de antes y de después quedan suaves.
- **Después de la carrera.** Te dice hasta cuándo ir solo suave según la distancia (3 días en 5 km, 5 en 10 km, 10 en media maratón y 21 en
  maratón; es una regla práctica). Al quitar un plan antes de su carrera, la carrera deja de estar marcada.
- **¿Algo de ayer?** (en Recuperación, opcional). Marcas en un toque alcohol, cena tarde, café de tarde, mucho estrés, pantallas en la cama o
  viaje, o «Nada de esto». Si un día no marcas nada, no pasa nada: no hay avisos ni rachas. Con unas semanas, «Lo que te afecta» compara tus
  noches con y sin cada cosa, y «A qué se puede deber» usa lo que marcaste.
- **Ciclo** (en Recuperación, en su propia ventana; solo en perfiles de mujer y opcional). Marcas cuándo te llega la regla, también las de hasta 13 meses atrás, y «Lo que viene» dice qué se
  acerca: entre qué días puede llegar la próxima (con un aviso el día antes, si quieres), qué sesión exigente cae cerca de los primeros días y cómo te tocaría la carrera. Si un día algo te
  molesta, lo marcas y tu sesión de hoy se puede cambiar por la próxima suave: también en el reloj. La fecha sola nunca cambia tu plan. Se puede ocultar en los demás teléfonos.
- **Tu año** (en Más). Cuánto entrenaste, tu músculo del año, lo que más creció (series de verdad, en el mismo gimnasio) y tus mejores tiempos si corres, mes por mes y con el
  año anterior. «Compartir» lo manda como imagen, sin decir en qué gimnasio entrenas.
- **Tu salud a largo plazo** (en Más). VO2max, pulso en reposo, sueño y ejercicio del último año, mes a mes, contra hace un año y contra lo que
  recomienda la OMS. Con «Informe para tu médico» se abre una hoja sobria. «Guardar o compartir PDF» arma el archivo en el mismo teléfono y abre la hoja de
  Compartir del iPhone; en el PC se descarga.
- **A qué hora salir** (en Hoy y en Correr). Con el pronóstico de donde corres, la mejor hora para tu próxima salida y a qué ritmo partir si solo
  puedes con calor. Cuenta el aire de todo el rato que vas a correr, prefiere tus horas de siempre y cambia a medida que pasa el día. Si da lo mismo,
  también lo dice. Al tocar una columna se ve a qué ritmo irías a esa hora.
- **Tus ritmos.** Tus últimas 5 sesiones rápidas contra lo pedido, con un estado (en tu ritmo, vas por delante, te están costando, variable o
  juntando datos), los 10 km con que se calculan tus ritmos y botones para hacerlos 20 segundos más rápidos o más lentos. Cada cambio, tuyo o
  propuesto por Pulsar, queda en un historial y el último se puede deshacer.

- **Cómo te fue** (en Hoy). Tus últimos 12 entrenamientos: los de gimnasio, con la imagen de cada ejercicio (al tocarla se abren sus series); los de correr, con el mismo dibujo de *Por km*, más breve, y la temperatura que había: cuánto te costó y a cuánto equivale en un día fresco; el resto, con sus columnas. En todos, tu récord si lo hubo y qué hacer la próxima vez.
  En el gimnasio, cada ejercicio contra la vez anterior en la misma rutina; corriendo, tu ritmo y tu pulso con lo que pasó escrito encima; en el cardio, el
  tiempo en la zona que tocaba. Si era una sesión de tu plan
  de carrera, se mide contra lo que pedía y dice qué sigue. El detalle
  (series, kilómetro a kilómetro, zonas) se abre solo si lo quieres.
- **Tu semana** (en Hoy). De lunes a domingo, contra tus 4 semanas anteriores: qué mejoró, qué faltó, tus récords y un
  solo consejo. Las flechas muestran las semanas anteriores. Aparece cuando la semana ya cerró y están todos sus datos.
- **Algo cambió en tu cuerpo** (en Hoy, solo cuando pasa). Avisa si 3 o más de estas señales se salen a la vez de lo tuyo:
  pulso en reposo, VFC, respiración, estrés y, si tu reloj la mide, la temperatura de tu piel. No es un diagnóstico; el detalle de cada día está en Recuperación.
- **Tu noche** (en Recuperación). Cuánto dormiste y a qué horas, con una barra partida en sueño profundo, REM y ligero; lo rayado es lo que faltó
  para lo que necesitabas según Garmin. Cada fase va con lo tuyo al lado y queda en rojo solo si baja de lo normal en ti. Si con tus noches se nota,
  dice cuánto REM ganas al dormir más. Las fases las estima el reloj, con bastante error: no cambian el consejo del día.
- **Dónde cayó anoche** (en Recuperación). VFC, pulso en reposo, respiración, temperatura y estrés tienen cada uno su línea, con una barra y el
  promedio de 7 días: la parte azul es lo normal en ti y el punto, tu última noche. Lo que se sale hacia el lado que preocupa queda en rojo. Arriba,
  una frase dice si todo está dentro de lo normal en ti o qué se salió, y qué hacer.
- **El detalle de cada dato** (al tocarlo). Tus 30 noches anteriores como puntitos sobre la barra, los promedios de 7 días, 4 semanas y hace
  3 meses, su gráfico con los períodos de siempre y, si la semana se salió de tus semanas anteriores, su propia barra. Se cierra con la ✕, tocando
  afuera o arrastrando la hoja hacia abajo.
- **A qué se puede deber** (en Recuperación, a la vista bajo el aviso, y en el de Hoy). Cuando algo se sale hacia el lado que preocupa, busca pistas en tus datos (un
  entrenamiento más fuerte o muy tarde, acostarte más tarde, dormir menos, más estrés) y nombra lo que el reloj no puede saber. No es un diagnóstico.
- **Regularidad de tu sueño** (en Recuperación). Qué tan parecidas son tus horas de dormirte y de despertar, de 0 a 100.
- **Qué músculos te conviene entrenar** (en Gimnasio y en Hoy, con Hevy). Ordena tus grupos musculares según las series que
  les faltan para su meta semanal (10; 12 en pantorrillas y tríceps) y si ya descansaron (2 días, o 3 si terminaste casi todo al fallo). Si hoy ya entrenaste,
  mira el día siguiente. Aquí nunca te dice qué rutina hacer: cuando eliges una, muestra cómo calza con eso.
- **Tu próxima sesión** (en Gimnasio, con Hevy). Eliges la rutina y Pulsar la ajusta por dentro: peso, repeticiones, cuántas series
  lleva cada ejercicio según lo que le falta a cada músculo en la semana, cuánto descansar y en cuáles puedes llegar al fallo. Los
  estudios detrás de cada regla están solo en «Cómo se calcula» (en Más), por tema: los números abren cada estudio. Hacer lo que te pide (bajar de peso,
  una descarga, cuidar una zona) nunca se cuenta como ir para atrás (`progresion.py`, `entreno.py`, `semana.py`).
- **Si la máquina está ocupada** (dentro de cada ejercicio, y en su nota de Hevy). Haz el que sigue y vuelve, o cámbiala por el que se muestra: la misma parte del músculo, otro equipo y el peso que
  te toca a ti en ese gimnasio. Si lo cambias, «Cómo te fue» dice «En vez de» y no que te lo saltaste (`programa.py`, `entreno.py`).
- **¿Qué tan cerca del fallo llegas?** (en Gimnasio → Progreso → Series y esfuerzo). Con cuántas repeticiones guardadas terminaron tus series de 4 semanas, en verde lo que pide Pulsar, y en qué
  ejercicios llegas al fallo sin que te lo pida (`fallo.py`).
- **¿Quieres sumarle algo?** (dentro de «Tu próxima sesión»). Como mucho dos ejercicios opcionales, de los que ya haces en ese gimnasio,
  cuando un músculo lleva muy pocas series. Van a Hevy solo si los marcas.
- **Gimnasio en tres partes** (con Hevy). «Entrenar» es solo lo de hoy: dónde estás y qué rutina toca. Al tocar una se abre en su propia
  vista, con cada ejercicio en una línea que se despliega. «Progreso» tiene el mapa, tus levantamientos y las series por semana.
  «Ajustes», lo que eliges tú.
- **¿Quién arma tus rutinas?** (en Gimnasio, Ajustes, con o sin Hevy). Lo decides tú y lo cambias cuando quieras. «Las armo yo»: Pulsar solo
  ajusta las tuyas. «Que las sugiera Pulsar»: dices tus días, tu tiempo, tu meta (músculo, fuerza, perder grasa o correr mejor), tu nivel, tu equipo y las zonas que quieres cuidar, y propone las
  rutinas: las mismas en todos tus gimnasios, con los pesos de cada uno. Cambias cualquier ejercicio por el que quieras de la lista completa.
- **Tú mandas en el orden.** Omite un entrenamiento, elige otro o reordénalos; también los ejercicios dentro de una rutina.
- **Ejercicios que me recomienda.** La lista completa, con una columna por gimnasio: desmarcas lo que no está o no te gusta.
- **Las partes de cada músculo** (`partes.py`). Entre los ejercicios de la semana se busca que cada parte tenga el suyo (cabezas del bíceps y del tríceps, los tres
  hombros…). «Series por músculo en una semana» se abre y dice a dónde va cada serie; los ejercicios se cambian y se buscan por parte.
- **Qué músculos quiero trabajar.** Un cuerpo se pinta con lo que eliges. «Más» va primero y lleva más series; «No» queda sin meta ni recomendaciones. También están los chicos: trapecios (subir los hombros), antebrazos, abductores (abrir las
  piernas) y aductores (cerrarlas). Además, cada 6 semanas las series de
  cada músculo suben o bajan según cómo va su fuerza; entre medio no se mueven (`avance.py`).
- **Semana de descarga.** La mitad de las series y menos peso: cuando la pides, cada 4, 6 u 8 semanas, o sugerida si bajan varios músculos a la vez.
- **Entrenar en Pulsar** (no necesita Hevy). Cada serie con su peso, repeticiones, RPE y tipo; descanso con aviso, temporizador, cronómetro, superseries,
  calentamiento, calculadora de discos y récords. Funciona sin internet y se sube solo al terminar. Con la llave de Hevy puedes mandar allá uno o todos
  tus entrenamientos, en privado. El aviso del descanso suena
  encima de tu música, sin pausarla, con Pulsar a la vista; en un iPhone bloqueado o en silencio no suena.
- **Tu progreso** (en Gimnasio). La semana, la fuerza de cada músculo en 6 semanas y qué hace Pulsar con eso, y cada ejercicio.
- **¿Es el mismo en tus gimnasios?** (en Gimnasio, con Hevy). El gimnasio sale del final del nombre de tus rutinas. Para cada
  ejercicio que haces en dos o más, también los de pesas libres, tú dices en cuáles es igual: ahí comparten historial, metas y
  récords. Si aparece un gimnasio nuevo, se vuelve a preguntar.
- **Qué hay detrás de Pulsar** (en Más). Tres papers en PDF, con figuras: cómo se arma un entrenamiento para ganar músculo, cómo se prepara una carrera y qué pasa con una lesión. Se leen
  ahí mismo o se descargan. Se rehacen con `python -m pulsar.papel.hacer` (necesita LaTeX) cuando cambia una regla; una prueba avisa si quedaron atrasados.
- **Dibujos sin Hevy.** Cada ejercicio de la lista de Pulsar tiene el suyo: son de Everkinetic (CC BY-SA 4.0, adaptados) y algunos hechos para
  Pulsar. El detalle está en `src/pulsar/web/figuras/LICENCIA.md`.
- **Imágenes de los ejercicios** (con la llave de Hevy). Son las miniaturas que entrega la API de Hevy: se cargan desde sus
  servidores y no se copian.
- **Tu semana de gimnasio** (en Gimnasio, con Hevy). Tú eliges qué rutina va cada día; Pulsar no propone ninguna. El plan
  se repite cada semana, marca lo que ya hiciste (aunque lo hayas cambiado de día) y cuenta cuántas series suma cada
  músculo. «Poner lo que hice la semana pasada» lo llena de una vez. El día que toca, «Tu próxima sesión» abre en esa
  rutina; sin plan, la eliges tú. Los planes del iPhone y del PC se guardan por separado, como las carreras.
- **El mapa de tus músculos** (en Gimnasio). Cada uno se pinta según sus series duras de la semana, de lunes a domingo:
  con las flechas ves las anteriores (hasta un año) y en «Todas» están juntas en una tabla. También está el promedio de 4 semanas. Toca un
  músculo para ver de qué ejercicios vienen. Los abductores se cuentan aparte de los glúteos.
- **Cambiar tus minutos no cambia tus ejercicios.** Con más tiempo se suman ejercicios y, si vuelves, quedan los mismos de antes. En pierna,
  un día suma abductores y el otro aductores. Un día de tirón suma encogimientos de hombros si caben en tu tiempo, sin quitarle series a nadie.
- **Mandar a Hevy** (en Gimnasio, con Hevy Pro conectado). Deja «Tu próxima sesión» en Hevy con los pesos y las
  repeticiones puestos en cada serie y el descanso en cada ejercicio, en una carpeta llamada «Pulsar». Si en tu rutina descansas más, o
  cambias el descanso en esa carpeta, se respeta el tuyo. Cada ejercicio lleva una nota con la meta, el esfuerzo
  y lo que hiciste la última vez; las notas tuyas se mantienen. Tus rutinas no se tocan, y si la mandas de nuevo se actualiza
  la misma.

La primera vez aparece también **Cómo sacarle provecho**: qué mirar cada día, cada semana, cada mes y
antes de una carrera. Se cierra con «Entendido» y se vuelve a abrir con «¿Cómo uso Pulsar?».

| Dónde | Qué hace |
|---|---|
| Barra lateral | Tus perfiles. Un clic y cambias de persona, sin iniciar sesión otra vez. **＋ Agregar cuenta** suma otra. |
| **Actualizar** | Trae lo nuevo de Garmin. Si pasaron más de 6 horas, se actualiza solo al abrir el perfil. |
| **Carreras** | Marca tus competencias. Las pasadas aparecen como líneas en los gráficos; la próxima, en el resumen con la cuenta regresiva. |
| **⋯** | Cambiar el nombre del perfil, volver a iniciar sesión si Garmin la venció, o eliminar el perfil (borra sus datos de este computador, no de Garmin). |
| Período y Tema | Último mes, 3 meses, 6 meses o todo; claro, oscuro o automático. |

Más abajo, **Cómo leer cada gráfico** explica en palabras simples qué significa cada uno, con tu
lectura de hoy. Al final hay una comparación con los números de Garmin y una tabla con los datos.

## En el iPhone, sin el PC prendido

Pulsar también puede vivir en **tu cuenta de GitHub**. Un servidor de GitHub trae lo nuevo de Garmin
varias veces al día, y también cuando abres la app, y tú lo miras desde el iPhone con el PC apagado.

| Qué | Dónde |
|---|---|
| Tus datos y tus sesiones de Garmin | Repositorio **privado** `pulsar-privado`: solo tú lo ves. Las sesiones y las bases completas van además cifradas. |
| La página que abres en el iPhone | Repositorio **público** `pulsar`, publicado con GitHub Pages. Solo tiene la app, **ningún dato tuyo**: sin tu llave no muestra nada. Si compartes Pulsar con otras personas, también el código (rama `codigo`), igual sin datos. |

¿Por qué dos? Con la cuenta gratis de GitHub, una página de GitHub Pages solo se publica desde un
repositorio público, y la página queda visible en internet. Por eso la página es solo el "cascarón"
y los datos quedan en el privado. El instalador se niega a subir datos a un repositorio público.

### Instalarlo (una sola vez, desde el PC)

1. Crea una cuenta en [github.com](https://github.com) si no tienes.
2. Instala la herramienta de GitHub:
   ```powershell
   winget install --id GitHub.cli
   ```
3. Cierra y abre PowerShell, y conecta la herramienta a tu cuenta (sigue lo que te pregunta):
   ```powershell
   gh auth login -s workflow
   ```
4. En esta carpeta:
   ```powershell
   .\pulsar.cmd nube
   ```
   Crea los dos repositorios, sube tus perfiles con sus sesiones de Garmin, deja lista la
   actualización automática y al final te muestra la dirección de tu página.

Las sesiones de Garmin **se mudan a la nube**: si vuelves a usar la app del PC, te pedirá iniciar
sesión otra vez. Para subir cambios del código o un perfil nuevo del PC, vuelve a correr
`.\pulsar.cmd nube`; la llave de cifrado se mantiene.

### En el iPhone

1. Abre la dirección de tu página en **Safari** (`https://<tu-usuario>.github.io/pulsar/`).
2. Toca **Compartir → Agregar a inicio** y abre Pulsar desde el ícono.
3. Elige **Ya tengo Pulsar** y toca **Crear la llave en GitHub**. En *Repository access* elige
   **Only select repositories** → `pulsar-privado`, baja hasta el final, toca **Generate token**,
   copia la llave, vuelve, pégala y toca **Conectar**.

| En el iPhone | Qué hace |
|---|---|
| **Actualizar** | Le pide al servidor que traiga lo nuevo de Garmin. Tarda 1 a 2 minutos; puedes salir de la app y volver. |
| **＋ Agregar cuenta** | Email, contraseña y, si Garmin lo pide, el código que te llega. La contraseña viaja cifrada, se usa una vez y no se guarda. La primera descarga tarda unos 10 minutos (más si tienes años de historia). |
| Los círculos de arriba | Tus perfiles: tocas uno y cambias de persona. |
| **Avisos** | Activa, cambia o apaga los avisos de ese teléfono. Más abajo está cómo funcionan. |
| **Carreras** (la bandera) y **⋯** | Igual que en el PC: armar tu plan o anotar una carrera, cambiar nombre, volver a iniciar sesión, actualizar todos, quitar perfil y desconectar este teléfono. |

**Los avisos.** Toca **Avisos** en la app abierta desde su ícono (en una pestaña de Safari el iPhone no los permite; necesita
iOS 16.4 o más nuevo), elige cuáles quieres y acepta el permiso. Llega uno de prueba al activarlos. Son cuatro:

- **Cómo te fue al entrenar**: cuando tu sesión ya está revisada, hasta un día y medio después.
- **Tu semana está lista**: el domingo desde las 18:00, o el lunes si faltaban datos.
- **Algo cambió en tu cuerpo**: una vez por racha, solo si varias señales del reloj se salen de lo tuyo a la vez.
- **Garmin te pide iniciar sesión**: cuando la sesión vence y la app dejó de recibir datos.

Llegan entre las 8:00 y las 22:00, junto con las actualizaciones automáticas: GitHub intenta una cada hora, pero a veces se
salta varias. Se
activan por perfil y por teléfono, y al tocarlos se abre justo lo que avisan.

**Sin internet se ve todo lo que ya tenías.** La app, los perfiles, los gráficos, las fotos de los ejercicios y los papers quedan
guardados en el teléfono. Arriba dice «Sin internet» y de cuándo son los datos, y se pone al día sola cuando vuelve la señal. Se guarda
por detrás, unos segundos después de abrir Pulsar con internet: la primera vez son unos 14 MB (las fotos vienen de Hevy, sin decirle
quién las pide) y después solo lo que cambió. En Android, con el ahorro de datos encendido, no se adelanta nada. «Desconectar este
dispositivo» también borra lo guardado.

**El gimnasio responde al instante, también sin internet.** Cambiar o vetar ejercicios, elegir músculos, ordenar, armar o
cambiar de plan, y guardar o borrar un entrenamiento se calcula en el propio teléfono, con el mismo código del servidor. GitHub
guarda la copia después, por detrás: junta varios cambios en una sola vuelta y, si no hay internet, espera. La primera vez el
teléfono baja unos 12 MB y los deja guardados. Si algo falla, todo sigue como antes: lo calcula el servidor. Necesitan internet
traer lo nuevo de Garmin y Hevy y mandar cosas a Hevy.

A tener en cuenta:

- GitHub a veces atrasa la actualización automática por horas. Por eso Pulsar pide una al abrirse, si tus datos tienen más
  de 45 minutos; **Actualizar** siempre está a mano.
- Garmin podría bloquear inicios de sesión desde los servidores de GitHub. Si pasa, agrega la cuenta
  en el PC y vuelve a correr `.\pulsar.cmd nube`: sube la sesión ya iniciada.
- Si la página no alcanza a cargar (poca señal, o GitHub la entrega incompleta), se abre la última copia buena que guardó
  el teléfono. Y al publicar una versión nueva, el instalador revisa que haya quedado completa.
- La llave del iPhone vence en un año y GitHub te avisa por correo. Para cambiarla: **⋯ → Desconectar
  este dispositivo** y crea otra.
- El plan gratis de GitHub incluye unos 2.000 minutos de servidor al mes para repositorios privados
  (GitHub lo cuenta como US$ 12 de uso). Pulsar usa entre 600 y 1.200. Si se acabaran y no tienes
  tarjeta registrada en GitHub, las actualizaciones se pausan hasta el mes siguiente; no te cobra.

### Que otra persona lo use con su propio GitHub

Cada persona guarda **sus datos en su propio GitHub**. Tu repositorio privado es solo tuyo: nadie entra
a él con otra cuenta. Para que otras personas instalen Pulsar desde tu página:

1. En el PC, una vez:
   ```powershell
   .\pulsar.cmd nube --compartir-codigo
   ```
   Publica el código de Pulsar, sin ningún dato, en la rama `codigo` de tu repositorio público. Las
   próximas veces basta con `.\pulsar.cmd nube`: recuerda que lo compartiste.
2. Mándale a esa persona la dirección de tu página. En su iPhone elige **Es mi primera vez** y sigue
   4 pasos: su cuenta de GitHub, su repositorio privado (un botón lo deja casi listo), su llave (otro
   botón) e **Instalar Pulsar**. En un minuto la página deja todo listo en su GitHub: crea su llave de
   cifrado ahí mismo, en el navegador, la guarda en los secretos de su repositorio y deja andando la
   actualización automática.
3. Después agrega su cuenta de Garmin, igual que tú.

Su servidor corre en su GitHub, con sus propios minutos gratis, y usa el código de tu rama `codigo`:
cuando actualizas Pulsar, le llega la mejora sola. Tú nunca ves sus datos, y esa persona tampoco ve
los tuyos.

## Qué muestra cada gráfico

Toca cualquier día en un gráfico (o usa **‹ ›** y el calendario) y todos los gráficos marcan esa fecha;
abajo aparecen tus números de ese día. Las flechitas (⤢) en la esquina de cada gráfico lo abren en
grande: ahí puedes acercar con dos dedos y elegir el período.

| Gráfico | En una frase |
|---|---|
| **Fitness y Fatiga** | Tu base de 6 semanas (Fitness) y tu cansancio de la última semana (Fatiga). |
| **Tu carga y tu franja** | Tu Fatiga sobre lo que tu cuerpo ya aguanta. Arriba de la franja, llevas más que de costumbre; abajo, menos. |
| **Frescura** | Fitness − Fatiga. Arriba: descansado de entrenar. Abajo: cargado. No incluye el sueño. Se mueve durante el día: sube de a poco mientras descansas, también de noche, y baja cuando entrenas. |
| **Fase y Fatiga, día a día** | Hacia dónde va tu Fitness (construcción, mantenimiento, descarga) y cómo amaneciste. |
| **Carga de cada día** | El esfuerzo de cada día (TRIMP): minutos ponderados por la intensidad del pulso. |
| **Tendencia al correr** | ¿Corres mejor o peor que hace unas semanas? Tu eficiencia de 2 semanas contra la de 6. Dentro de la franja gris es lo que varías de una salida a otra, no un cambio. |
| **Nivel de corredor** | Metros que avanzas por cada latido sobre tu pulso de reposo. Más alto = más en forma. |
| **Variabilidad del pulso (VFC)** | Tu VFC de cada noche y tu rango normal. Si el promedio de 7 días cae bajo la franja, tu cuerpo pide calma. |
| **Pulso en reposo** | Cada mañana. Varios latidos sobre lo normal suelen ser cansancio, estrés o un resfrío que viene. |
| **Sueño** | Horas dormidas cada noche; la línea punteada es lo que Garmin estima que necesitabas (o 7 horas, si tu reloj no lo calcula). |
| **Respiración de noche** | Cuántas veces respiras por minuto, dormido. Aparece solo si tu reloj la mide. |
| **Temperatura de la piel** | Cuánto se alejó cada noche de tu nivel de siempre. Aparece solo si tu reloj la mide. |
| **Kilómetros por semana** | Lo que corres de lunes a domingo; el punto es tu salida más larga. |
| **Intensidad por semana** | Minutos en cada zona de pulso de Garmin. |
| **Pulsar vs Garmin** | La carga de cada actividad según Pulsar y según Garmin, para comparar. |

Estos índices orientan; no reemplazan cómo te sientes ni el consejo de un entrenador o un médico.

## Línea de comandos

Todo lo de la app también se puede hacer desde PowerShell. Cada comando usa el último perfil
abierto, u otro con `--perfil ID` (el id o el nombre).

```powershell
.\pulsar.cmd perfiles
```

| Comando | Qué hace |
|---|---|
| `.\pulsar.cmd` o `.\pulsar.cmd app` | Abre la app (`--puerto`, `--no-abrir`). |
| `.\pulsar.cmd perfiles` | Lista los perfiles (con el email enmascarado). |
| `.\pulsar.cmd login` | Agrega una cuenta (o renueva la sesión de `--perfil`). |
| `.\pulsar.cmd sync` | Descarga lo nuevo. Opciones: `--full`, `--since AAAA-MM-DD`, `--no-details`, `--no-daily`, `--delay`. |
| `.\pulsar.cmd status` | Qué datos hay en la base local. |
| `.\pulsar.cmd dashboard` | Exporta los gráficos a un HTML que funciona sin la app (`--salida`, `--no-abrir`). |
| `.\pulsar.cmd carrera 2026-08-30 "Media maratón"` | Marca una carrera (sin fecha, lista; con `--borrar`, desmarca). |
| `.\pulsar.cmd hevy` | Tu gimnasio anotado en Hevy: `conectar`, `importar ARCHIVO`, `mandar [RUTINA]`, `desconectar`. Sin nada más, muestra cómo está. |
| `.\pulsar.cmd rebuild` | Vuelve a interpretar los datos guardados sin descargar nada. |
| `.\pulsar.cmd logout` | Borra la sesión de Garmin de un perfil (sus datos quedan). |
| `.\pulsar.cmd nube` | Instala o actualiza la versión para iPhone en tu GitHub (ver arriba). Opciones: `--privado`, `--publico`, `--zona`, `--sin-perfiles`, `--no-esperar`, `--compartir-codigo` (para que otras personas lo instalen en su GitHub). |

## Dónde quedan los datos

| Qué | Dónde |
|---|---|
| Lista de perfiles | `data/perfiles.json` |
| Datos de cada perfil | `data/perfiles/<id>/datos.db` (SQLite) |
| Sesiones de Garmin | `%USERPROFILE%\.pulsar\sesiones\<id>\garmin_tokens.json` |
| Registro de la app | `data/pulsar.log` |
| Versión en la nube | Repositorio `pulsar-privado` en GitHub; su llave de cifrado, también en `%USERPROFILE%\.pulsar\nube` |

Cada base guarda las actividades (`activities`), su detalle segundo a segundo
(`activity_samples`), los datos diarios (`daily`) y tus parámetros (`athlete`). También guarda
las respuestas originales de Garmin: si Garmin cambia un formato, basta con ajustar
`src/pulsar/parsers.py` y correr `rebuild`. Para usar otras carpetas, define `PULSAR_DATA` y
`PULSAR_SESSIONS`.

## Privacidad

- Sin la versión en la nube, tus datos no salen de este computador: no hay servidor en internet ni
  cuentas de Pulsar. La única excepción es la temperatura de tus corridas.
- Para saber la temperatura, al actualizar se le pregunta a [Open-Meteo](https://open-meteo.com) (gratis, sin cuenta; datos CC BY 4.0). Se le manda
  solo la zona de cada salida, redondeada a unos 10 km, la altura redondeada a 50 m y meses completos: nunca tu nombre, tu recorrido ni
  qué días corriste. Para decirte a qué hora conviene salir se pide además el pronóstico de los próximos días, solo para la zona de tu última
  salida. Se apaga en **Más** › *Temperatura al correr*.
- Con la versión en la nube, todo queda en tu repositorio **privado** de GitHub. Las sesiones de
  Garmin y las bases completas van además cifradas; la llave para abrirlas está solo en un secreto
  de ese repositorio y en este PC. La página pública no tiene datos, y la llave del iPhone sirve
  solo para `pulsar-privado`.
- Los avisos pasan por el servicio de tu teléfono (el de Apple, en el iPhone), cifrados para que solo ese teléfono los lea.
  Nunca llevan tus datos de salud, porque se ven con la pantalla bloqueada.
- La app solo atiende a este computador (`127.0.0.1`), con una clave nueva cada vez que se abre,
  así que otras páginas web no pueden usarla.
- El botón de Plotly para "compartir en la nube" está desactivado.
- En pantalla los emails aparecen enmascarados (`an•••@gmail.com`).

## A tener en cuenta

- Pulsar usa [`garminconnect`](https://github.com/cyberjunky/python-garminconnect), una librería
  **no oficial** (la API oficial de Garmin es solo para empresas aprobadas). Si Garmin cambia algo
  y deja de funcionar, actualizar la librería suele resolverlo.
- Si Garmin limita las consultas, Pulsar espera y reintenta; si el límite sigue, se detiene sin
  perder lo descargado.
- Solo corre una sincronización a la vez por perfil.
- Es normal que falten algunos datos algunos días: el readiness de los primeros días (el reloj se
  calibra), la carga crónica mientras Garmin tiene el estado de entrenamiento en pausa y la SpO2
  si el reloj no la mide de noche.
- La eficiencia (fI) solo usa carreras al aire libre: en la cinta el ritmo del reloj no es
  confiable. Descuenta el calor si se sabe qué temperatura había; el sol, la sombra y el viento no.

## Desarrollo

```powershell
$env:UV_PROJECT_ENVIRONMENT = "$env:USERPROFILE\.venvs\pulsar"; uv run pytest
```

Código en `src/pulsar/`:

| Archivo | Qué hace |
|---|---|
| `app.py`, `ui.py`, `web/` | La app: servidor local, páginas, estilos y comportamiento. |
| `profiles.py` | Perfiles: crear, renombrar, borrar y pasar los datos de versiones anteriores. |
| `garmin.py`, `sync.py` | Login y descarga desde Garmin. |
| `parsers.py`, `db.py`, `lock.py` | Interpretación de las respuestas, base de datos y candado. |
| `load.py`, `efficiency.py`, `states.py`, `analysis.py` | El modelo: TRIMP, Fitness/Fatiga/Frescura, fI y estados. |
| `descanso.py` | Qué movió tu Frescura hoy, paso a paso. |
| `coach.py`, `semana.py` | El resumen de hoy y el de cada semana: qué significan tus números y qué hacer con ellos. |
| `vistazo.py` | Las curvas de las tarjetas de Hoy. |
| `hoy.py` | Lo primero de Hoy: tu salida o tu rutina de gimnasio, de un vistazo. |
| `fases.py` | Las fases de tu sueño contra lo tuyo, y cuánto REM ganas al dormir más. |
| `reposo.py` | El promedio de 4 semanas de tu pulso en reposo y el de hace 3 meses. |
| `diario.py` | Tu diario de hábitos (opcional) y qué de eso te afecta, comparando tus noches. |
| `ciclo.py` | Tu ciclo menstrual, si lo marcas: en qué día vas, cuándo puede llegar la próxima y cómo te sientes (solo en perfiles de mujer). |
| `ciclo_vista.py` | Su ventana en Recuperación: lo que viene, tu sesión de hoy, tus fechas y tu carrera. |
| `salud.py`, `informe.py` | Tu salud a largo plazo, mes a mes, y el informe para tu médico. |
| `cardio.py` | Cardio para quien no corre seguido: los minutos de la semana, lo que falta y tus meses. |
| `anual.py` | Tu año en una pantalla y la imagen para compartir. |
| `causas.py` | A qué se puede deber que algo se salga de lo normal. |
| `insights.py`, `horarios.py`, `senales.py` | Recuperación, sueño que falta, regularidad de tus horarios y el aviso de «algo cambió en tu cuerpo». |
| `gym.py`, `progresion.py`, `cuerpo.py` | El gimnasio: series, próxima sesión y mapa de los músculos. |
| `dosis.py` | Cuántas series lleva hoy cada ejercicio y qué músculo conviene adelantar. |
| `fallo.py` | Qué tan cerca del fallo terminan tus series, contra lo que se pidió. |
| `sugerencias.py` | Los ejercicios opcionales que se le podrían sumar a una rutina. |
| `iguales.py` | Qué ejercicios son iguales en tus gimnasios. |
| `programa.py`, `avance.py`, `catalogo.py` | Las rutinas que sugiere Pulsar, la meta de cada músculo según su fuerza y la lista propia de ejercicios. |
| `registro.py`, `entrenar.py`, `web/entreno.js` | Entrenar en Pulsar: lo que se anota, lo que necesita la página y la pantalla. |
| `memoria.py` | Lo que ya se calculó con los mismos datos no se vuelve a calcular. |
| `movil.py`, `web/nube/motor.js` | El gimnasio calculado en el teléfono, con [Pyodide](https://pyodide.org) (licencia MPL 2.0). |
| `hevy.py`, `rutinas.py` | Conexión con Hevy: leer tus entrenamientos y mandar tu próxima sesión. |
| `piloto.py`, `rendir.py`, `prueba.py` | El piloto automático de Hevy, lo que te hace rendir y las pruebas de 4 semanas. |
| `corredor.py` | La pantalla de Correr de quien corre sin un plan: su semana, sus marcas y cómo mejora. |
| `clima.py`, `calor.py` | Qué temperatura había en cada corrida, cuánto frena el calor (a ti y en los estudios) y cómo se muestra. |
| `pronostico.py`, `mejor_hora.py` | El pronóstico de donde corres y, con él, a qué hora conviene salir y a qué ritmo. |
| `kilometros.py` | Cómo te fue en cada kilómetro de tus últimas salidas, y por qué. |
| `musculos.py` | Qué grupos musculares conviene entrenar hoy, según tus series y tu descanso. |
| `entreno.py` | Cómo te fue en cada entrenamiento: gimnasio, correr y otro cardio. |
| `futuro.py`, `web/futuro.js` | Lo que viene: si paras los días que tú digas, cómo llegas a tu carrera y cómo correr ese día, con sus geles. |
| `franja.py` | Tu franja: cuánta Fatiga aguanta hoy tu Fitness, y dónde quedarías con tus sesiones de siempre. |
| `columnas.py` | Las columnas de «Cómo te fue»: qué se dibuja en cada deporte; el gimnasio lleva las imágenes de sus ejercicios y correr, la curva o la huella. |
| `curva.py`, `huella.py` | Los dibujos de una salida: la curva de tu ritmo y tu pulso, y la huella de una sesión con series. Los usan «Por km», la semana y «Cómo te fue». |
| `plan_semanal.py` | Tu semana de gimnasio: las rutinas que elegiste para cada día y cómo vas. |
| `charts.py`, `dashboard.py`, `web/graficos.js` | Los gráficos, la página que los ordena y cómo se recorren (día elegido, zoom). |
| `cli.py`, `config.py`, `formats.py` | Comandos, rutas y formato de números y fechas. |
| `nube.py` | Lo que corre en GitHub Actions: actualizar, agregar cuentas, carreras y el almacén cifrado. |
| `nube_instalar.py`, `nube_web.py`, `web/nube/` | El instalador `pulsar nube` y la página del iPhone (que también instala Pulsar en el GitHub de otras personas; `sello.js` cifra la llave para los secretos de GitHub). |
| `carrera.py`, `ajustes.py` | Tu plan de carrera: tu forma, la meta razonable, las sesiones y cuándo conviene cambiarlas. |
| `ejecucion.py` | Cómo te salió cada sesión del plan, tramo por tramo, y qué tramos faltaron. |
| `leccion.py` | Cuando una sesión no sale: qué pasó, por qué pudo ser y qué hacer ahora. |
| `traer.py` | Usar como plan los entrenamientos que ya están en tu calendario de Garmin. |
| `reloj.py`, `entrenador.py` | Mandar las sesiones a Garmin y atender lo que pide la página sobre el plan. |
| `carrera_vista.py`, `web/carrera.js` | Cómo se ve el plan y el formulario que opina de tu meta. |
| `avisos.py`, `web/nube/sw.js` | Los avisos en el teléfono: qué avisar, a qué hora, cifrarlos y mostrarlos. |
| `web/nube/sw.js`, `web/nube/nube.js` | Lo que queda guardado en el teléfono para ver Pulsar sin internet. |
| `github.py`, `cifrado.py` | Conexión con GitHub y cifrado. |

Para probar la página del iPhone sin GitHub ni Garmin de verdad (los datos de prueba están al
comienzo del archivo):

```powershell
$env:UV_PROJECT_ENVIRONMENT = "$env:USERPROFILE\.venvs\pulsar"; uv run python tests/servidor_prueba_nube.py
```

Se abre en http://127.0.0.1:8760. Con `--nuevo` al final, la página se abre como la vería otra persona
la primera vez, con un repositorio vacío donde instalar Pulsar.

---

Escrito por Matías Hernán
