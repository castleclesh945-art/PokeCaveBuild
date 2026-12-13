# Biel Hazzard Mobile — diagnóstico de captura no Android

Esta compilação reproduz os gestos de uma hunt gravada e permite testar a
captura da tela e a simulação de rotas em SQMs.

## Selecionar o jogo e calibrar automaticamente

1. Em **Escolher jogo para captura**, selecione o aplicativo do jogo.
2. Ative a captura e autorize a tela inteira no Android. Com um jogo escolhido,
   o app analisa quadros apenas enquanto ele estiver em primeiro plano.
3. Toque em **Mostrar controles** para abrir o jogo selecionado. Na primeira
   vez, use **Direções** para indicar os quatro controles. As posições ficam
   salvas para esse aplicativo, resolução e orientação.
4. Com **Calibrar automaticamente ao abrir o jogo** marcado, o app mede um
   passo para leste e um para sul pela câmera. Comece em uma área que permita
   esses movimentos. Se a medição falhar, confira a mensagem do controle
   flutuante e use **Calibrar Cena** para tentar manualmente.

## Reproduzir uma hunt gravada

1. Selecione a hunt em **Minhas hunts** e toque em **Mostrar controles**.
2. Abra o jogo na mesma resolução e orientação da gravação e volte ao ponto
   inicial. Toque em **Start** para reproduzir os gestos.
3. Ao passar por um Stand, a reprodução respeita os tempos gravados e segue
   automaticamente. Use **Parar** para impedir os próximos gestos. Por padrão,
   a rota roda uma vez.

A reprodução segue os toques e tempos salvos. O planejamento por SQMs permanece
disponível como simulação manual e depende de validação para comandar o jogo.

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

A análise lê os pixels do recorte diretamente da captura, com intervalo mínimo
de 80 ms entre amostras. A frequência real depende dos quadros que o Android
entrega e do tempo de processamento no aparelho.

O recorte de diagnóstico depende da geometria de referência do minimapa. Em
paisagem, pare em um local onde seja possível andar um SQM para leste e um
para sul. Toque em **Calibrar**, ande exatamente um SQM para leste, espere o
personagem parar e toque em **Calibrar** de novo. Toque mais uma vez para
registrar o início do eixo vertical e repita o procedimento andando um SQM para
sul. Faça cada passo em até 30 segundos. Se o recorte estiver indisponível ou o
movimento for rejeitado, siga a instrução exibida no controle flutuante.

O fim da calibração registra a origem relativa `0,0` e sua referência visual
em memória. O controle passa a exibir a posição em SQMs enquanto a sequência
de quadros for confiável. Após uma lacuna, retorne à origem e mantenha o
personagem parado até dois quadros confirmarem a referência. Reinicie a captura
para recalibrar se mudar o zoom do minimapa. Redimensionar, girar ou encerrar
a captura descarta a calibração.

Se o minimapa fica parado enquanto o personagem anda, use **Calibrar Cena**.
Aguarde o app capturar o quadro e mostrar a direção antes de se mover. Siga os
mesmos passos de um SQM para leste e para sul. A câmera precisa
acompanhar o personagem para que a cena deslize na tela. Trocar entre as fontes
descarta a calibração e o traçado relativos à fonte anterior.

### Traçar e simular uma rota em SQMs

1. Depois da calibração, toque em **Traçar SQM** no ponto inicial. Ande devagar,
   um SQM cardinal por vez, e aguarde a leitura após cada passo.
2. Em cada ponto de parada, pare e toque em **Stand SQM**. Toque em
   **Traçar SQM** novamente para concluir o traçado.
3. Volte manualmente ao primeiro SQM e toque em **Simular**. Siga as direções
   que aparecem no controle. O ensaio indica a chegada aos Stands marcados
   e ao fim da rota. Cada passo ainda é feito manualmente. Um Stand registrado
   também pode servir de referência visual para recuperar a posição na sessão.
4. Teste uma perda de leitura e um salto de mais de um SQM durante o traçado.
   O app deve pedir para recomeçar. A simulação usa apenas células percorridas
   com posição confiável. O traçado fica em memória durante a captura.

### Validação da execução experimental em SQMs

Em um jogo com quatro botões direcionais, toque em **Direções** e indique os
botões de norte, leste, sul e oeste na ordem exibida. Os toques de configuração
são interceptados pelo app. Calibre, trace a rota, volte à origem e toque em
**Rodar SQM**. O app usa os botões configurados para emitir um passo por vez.
Um quadro novo confirma o deslocamento ou permite recalcular por um trecho
alternativo já percorrido. Se o personagem sair do trajeto previsto, o app
busca um caminho até o último Stand confirmado, ou até a origem se ainda não
tiver chegado a um Stand, e então retoma a rota.
As direções precisam ser configuradas novamente
quando o serviço for reiniciado.

Antes de considerar a navegação automática validada, falta verificar a posição em capturas
reais e ligar o reconhecimento de terreno ao planejador. No POCO F5 Pro,
registre o minimapa em duas geometrias, com a cruz central visível. Inclua
passos de distância conhecida nos quatro sentidos e uma volta ao ponto inicial.
Para terreno e Stands, registre piso livre, paredes, uma passagem bloqueada e
depois liberada, efeitos e animações. Identifique em cada trecho o que se moveu
e onde o personagem realmente parou. Essas amostras permitem medir erros de
posição e distinguir bloqueios temporários de paredes antes de testar desvios,
retorno à rota e estabilidade durante uma hunt prolongada.

O workflow `Biel Hazzard Android` executa os testes do núcleo Java e gera o APK
com SDK 35, Android mínimo 7.0 (API 24) e alvo API 34. A suíte cobre entradas
controladas para movimento e navegação. O teste dentro do Pokétibia/PokeXJunior
é necessário para verificar o comportamento com os dados reais.


## Analisar uma gravação sem abrir o jogo

Com FFmpeg e JDK instalados, execute
`tools/replay-android-capture.sh gravacao.mp4 > leitura.csv`. O relatório
compara quadros a 12 Hz no minimapa e na cena. `identical` indica pixels
iguais, `changed_unmatched` indica que os pixels mudaram sem que o leitor
encontrasse um deslocamento confiável. Os vetores são em pixels do recorte.
A análise é local e não envia comandos de movimento.

## Testar localização por mapa de referência

`tools/locate-minimap.py referencia.png recorte.png` usa OpenCV e NumPy para
procurar o recorte do minimapa em uma imagem da mesma escala e do mesmo andar.
O resultado localiza o centro do recorte em pixels da imagem de referência.
O protótipo analisa imagens fora do jogo. A leitura do arquivo
`preview.mmp` distribuído pelo cliente oficial ainda precisa ser verificada.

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
