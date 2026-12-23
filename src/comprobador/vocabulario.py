"""Palabras que puede llevar una frase de demografía sin cambiar lo que mide.

En demografía, las reglas solo juzgan frases que no digan nada más que esto. Una palabra de fuera
("tráfico", "edad media") cambia lo que se mide: la frase va al buscador, que pregunta. Así, si
falta una palabra, el fallo es preguntar de más y no dar un veredicto con otra cifra.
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
VOCABULARIO = set(palabras(TEMA + CANTIDAD_Y_CAMBIO + TIEMPO_Y_LUGAR))
