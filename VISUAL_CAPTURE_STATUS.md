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
validade após lacunas ou leituras inválidas e exige uma nova origem. A posição
anterior fica disponível apenas como referência histórica.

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
