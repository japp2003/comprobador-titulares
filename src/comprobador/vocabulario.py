"""Palabras que puede llevar una frase sin cambiar lo que mide.

Las reglas solo juzgan frases que no digan nada más que esto. Una palabra de fuera
("tráfico", "edad media", "acumulada") puede cambiar lo que se mide: la frase va al buscador, que
pregunta. Así, si falta una palabra, el fallo es preguntar de más y no dar un veredicto con otra
cifra.
"""

from .buscar import palabras

TEMA = """
población habitantes españoles residentes somos personas gente ciudadanos extranjeros
inmigrantes migrantes inmigración inmigraciones nacidos fuera extranjero saldo migratorio
migración neta nacimientos nacieron nacen natalidad bebés niños defunciones muertes murieron
mueren fallecieron fallecidos mortalidad extranjera origen nacionalidad
"""
CANTIDAD_Y_CAMBIO = """
millón millones mil miles casi cerca unos alrededor aproximadamente rozar superar pasar alcanzar
llegar llegaron llegan entrar entraron entran venir vinieron vienen recibir recibió recibe
acoger acogió haber hubo había hay son eran fue fueron es sea tener tiene tenía tuvo vivir viven
vivían vive sumar suma contar cuenta ganar gana ganó perder pierde perdió crecer creció crece
crecido aumentar aumentó aumenta aumentado subir subió sube subido bajar bajó baja bajado caer
cayó cae caído reducir redujo reduce descender descendió desciende registrar registró
registraron registra situar sitúa situó representan representa suponen supone ser total número
cifra porcentaje proporción parte doble triple mitad tercio cuarto veces menos mayor menor nivel
récord máximo mínimo histórico nunca bajaron subieron crecieron aumentaron cayeron descendieron
hundir hundió hundido desplomar desplomó disparar disparó disparado
hundieron desplomaron dispararon redujeron
"""
TIEMPO_Y_LUGAR = """
año años último última últimos pasado actual actualmente hoy ahora ya aún mes meses trimestre
primer primero segundo tercer cuarto enero febrero marzo abril mayo junio julio agosto
septiembre octubre noviembre diciembre desde hasta durante cierre final principio comienzo
anterior frente respecto comparación tras entre país países españa españolas española ue europa
europea unión alemania francia nuestro nuestra también solo además todo todos toda todas cada
otro otra nuevo nuevos nuevas según ine eurostat datos
"""
# Paro, precios, PIB y vivienda. «Nuevo» y «primero» no están: la vivienda nueva es otra cifra.
ECONOMIA = """
paro parado parados parada desempleo desempleado desempleados tasa inflación ipc ipca precio precios
consumo consumidores coste vida pib producto interior bruto economía económico crecimiento vivienda
casa casas piso pisos población personas español
"""
# Palabras que dan el tono o la forma de medir la cifra general, no otra cifra.
SIN_PESO = """
media general interanual anual trimestral mensual dato conocer conocido conocemos hemos publicado
confirma confirmado entorno torno ronda rondar aproximado cercano prácticamente superó superan
duplicar duplicó triplicar triplicó llega llegó entra entró hace ciento punto puntos
porcentual porcentuales tenemos encima debajo comprar cerrar cerró negativo negativa rojos
alivio tregua respiro dan vuelve volvió acabamos acaba
acabó termina terminó sigue siguen continúa
"""
# Con qué se compara y quién gobernaba: no cambian la cifra.
COMPARAR_Y_CONTEXTO = """
alto alta altos altas bajo baja inferior superior elevado elevada igual medio medios pasó pasa
décima décimas dígito dígitos movió mueve siendo seguir recortar recortó recorta rebasar rebasa
rondan rondaba era está están estaba estamos epa vez pandemia covid crisis techo encuentra
francés francesa franceses roza dobla frena frenan
gobierno gobierna gobiernan gobernar gobernamos ustedes nosotros llegada llegaron presidente
moncloa sánchez pedro rajoy socialista socialistas sanchismo populares
"""
_NO_EN_ECONOMIA = "primer primero segundo tercer nuevo nueva nuevos nuevas otro otra parte"
VOCABULARIO_ECONOMIA = set(
    palabras(ECONOMIA + SIN_PESO + COMPARAR_Y_CONTEXTO + CANTIDAD_Y_CAMBIO + TIEMPO_Y_LUGAR)
) - set(palabras(_NO_EN_ECONOMIA))
VOCABULARIO = set(palabras(TEMA + CANTIDAD_Y_CAMBIO + TIEMPO_Y_LUGAR))
