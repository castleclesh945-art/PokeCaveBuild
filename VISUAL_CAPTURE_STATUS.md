# Biel Hazzard Mobile — captura visual experimental

## Implementado nesta etapa

- Captura da tela iniciada somente depois da confirmação explícita do Android (MediaProjection).
- Serviço em primeiro plano com notificação persistente durante a captura.
- Conversão local dos quadros para escala de cinza e redução para metade da resolução.
- Os quadros ficam em memória do processo; este serviço não grava screenshots nem transmite imagens pela rede.
- Estimativa experimental de translação global entre quadros por correspondência de blocos.
- Diagnóstico da captura e do vetor estimado exibido no overlay da ferramenta.

## Como habilitar no Android

1. Instale o APK de teste gerado pelo workflow.
2. Abra o Biel Hazzard Mobile e habilite o serviço em Acessibilidade para exibir os controles no jogo.
3. Volte ao aplicativo e toque em **Ativar captura visual**.
4. Confirme a janela de compartilhamento/captura de tela do Android.
5. Abra o jogo e mostre os controles. O overlay deve indicar a resolução capturada e, quando houver correspondências suficientes, o movimento visual estimado.
6. Para encerrar, use **Parar captura visual** no aplicativo ou interrompa a captura pelo sistema Android.

## Limitações importantes

O vetor atual descreve deslocamento visual global da cena entre dois quadros. Ele não identifica o personagem, não converte pixels em SQM, não identifica o minimapa, não reconhece paredes/portas/escadas e não prova que o personagem caminhou para a célula desejada. Câmera parada, animações, efeitos e overlays podem produzir vetores inválidos ou enganosos.

Por segurança, esse dado é apenas diagnóstico. Ele ainda não está conectado a comandos automáticos de navegação. O motor A* continua usando células de mapa fornecidas por outra fonte; não existe ainda um mapa real extraído automaticamente do jogo.

## Validação necessária no dispositivo

Testar no POCO F5 Pro com Android 15: autorização, captura em segundo plano, rotação/resolução, sobreposição do controle, consumo de memória/CPU, parada e retomada do serviço. Em seguida será necessário obter exemplos reais do minimapa e da tela do jogo para desenvolver e validar localização do jogador e conversão de movimento em células do mapa.
