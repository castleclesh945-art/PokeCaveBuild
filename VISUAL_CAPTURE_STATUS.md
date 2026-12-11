# Biel Hazzard Mobile — diagnóstico de captura no Android

Esta compilação permite testar a captura da tela, o controle flutuante e a gestão
de hunts. A navegação automática permanece bloqueada por segurança.

## Instalação e teste no Android 15

1. Se houver uma versão assinada com outra chave, exporte as hunts antes de
   removê-la. O Android só aceita atualizações com uma assinatura compatível.
2. Instale o APK de diagnóstico. Abra **Biel Hazzard Mobile** e ative seu serviço
   em **Acessibilidade**. Nos aparelhos que exibirem a opção **Permitir
   configurações restritas**, ela fica nas informações do aplicativo.
3. Em **Ativar captura visual**, autorize o compartilhamento da tela. A captura
   é processada no aparelho. Os quadros ficam em memória.
4. Toque em **Mostrar controles** e abra o jogo. Confirme a indicação de captura
   ativa. Em paisagem, observe se o recorte experimental responde quando o mapa
   desliza sob a cruz fixa. O vetor representa o deslocamento do mapa em pixels.
5. Teste a gravação, o salvamento ao parar, a seleção, a renomeação, a exclusão e
   a importação e exportação de hunts.
6. Gire a tela e verifique se o estado indica a transição e volta a mostrar
   quadros recentes. Interrompa a captura pelo app ou pelo Android e confirme
   que o controle deixa de informar movimento recente.

## Validação da navegação

O recorte de diagnóstico ainda depende da geometria de referência. A calibração
em SQMs depende de deslocamentos conhecidos no jogo. A posição relativa perde
validade após lacunas ou leituras inválidas. O núcleo pode restaurar a origem
anterior quando dois quadros consecutivos confirmam a mesma referência visual
verificada. Esse fluxo ainda depende de uma fonte de posições conhecidas no
aplicativo para registrar as referências iniciais. O serviço MediaProjection
já entrega os recortes ao núcleo. A leitura ao vivo continua em pixels enquanto
não houver deslocamentos conhecidos para calibrar a escala em SQMs.

Para ligar a navegação ao jogo é preciso obter capturas reais com a cruz central
e movimento de distância conhecida, em mais de uma geometria. Para validar
terreno e Stands, são necessárias sequências rotuladas com piso, paredes,
passagens bloqueadas e liberadas, efeitos e animações. Ainda precisam de
validação no POCO F5 Pro a posição, os desvios, o retorno à rota e a estabilidade
durante uma hunt prolongada.

O workflow `Biel Hazzard Android` executa os testes do núcleo Java e gera o APK
com SDK 35, Android mínimo 7.0 (API 24) e alvo API 34. A suíte cobre entradas
controladas para movimento e navegação. O teste dentro do Pokétibia/PokeXJunior
é necessário para verificar o comportamento com os dados reais.


## Referências comparadas

- [PyTibiaBot](https://github.com/jmjp/PyTibiaBot) usa marcas visíveis do minimapa
  como pontos de referência e depende de recursos da interface do Tibia.
- [Tibia Bot 12](https://github.com/leoee/Tibia-Bot-12-) usa configuração visual
  da interface e [tibia_bot](https://github.com/blade1143/tibia_bot) usa
  correspondência de imagens para ações pontuais.
- [Biel Neon para desktop](https://github.com/castleclesh945-art/PokeCaveBuild/tree/codex/biel-sqm-route-recovery/biel-neon-build)
  combina regiões da imagem para estimar movimento e guarda conexões percorridas.
- [ORB-SLAM3](https://github.com/UZ-SLAMLab/ORB_SLAM3) e
  [SLAM Toolbox](https://github.com/stevemacenski/slam_toolbox) ilustram a
  recuperação de pose a partir de referências já mapeadas.

No Android, a referência visual precisa bater em dois quadros antes de restaurar
a posição. O planejador recebe a posição convertida para a grade e só pode usar
células confirmadas. A rota original continua imutável durante o desvio.


## Limites de progresso e obstáculos temporários

O núcleo interrompe uma execução se continuar indicando movimento sem observar
deslocamento por quatro segundos, se voltar repetidamente à mesma célula ou se
percorrer mais de 64 transições sem alcançar outro ponto da rota. A espera por
posição confiável ou passagem livre não conta no limite de quatro segundos.
Esses valores iniciais precisam ser medidos com o jogo em execução.

Uma classificação confiável de ocupação temporária pode bloquear uma célula
já confirmada como livre até o vencimento do registro. A remoção desse bloqueio
preserva o terreno original. A detecção automática de Stands ainda precisa de
quadros reais para alimentar essa classificação.

Referências para essas regras
- [Nav2 SimpleProgressChecker](https://github.com/ros-navigation/navigation2/blob/main/nav2_controller/plugins/simple_progress_checker.cpp)
- [ROS 2 OccupancyGrid](https://github.com/ros2/common_interfaces/blob/rolling/nav_msgs/msg/OccupancyGrid.msg)
- [OpenCV Template Matching](https://docs.opencv.org/4.x/de/da9/tutorial_template_matching.html)
