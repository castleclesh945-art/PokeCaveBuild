# Referência visual de Kanto

A [wiki do otP Online](https://wiki.otponline.com/Mapa_Kanto) publica um [PNG de Kanto](https://wiki.otponline.com/images/2/2c/Mapa_de_Kanto-.png) de 1112 × 1200 pixels que inclui Saffron. Baixe o PNG diretamente da fonte para usar com `python tools/locate-minimap.py mapa.png recorte.png`. Use `--zoom N` quando cada pixel do PNG ocupar N pixels no recorte da captura.

O localizador recuperou os centros (650, 510), (690, 450) e (600, 500) de recortes de 48 × 48 pixels tirados do próprio PNG, com uma cruz desenhada no centro. Essas coordenadas são pixels da imagem. A conversão para SQMs e a correspondência com um quadro real do jogo ainda precisam ser verificadas antes da integração ao APK e ao EXE.

O cliente também contém `modules/game_minimap.otpz` dentro de `data.zip`. O arquivo interno `areas/preview.mmp` não foi decodificado.
