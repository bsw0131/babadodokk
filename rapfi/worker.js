// Rapfi build and source are documented at https://gomocalc.github.io/.
importScripts('/rapfi/rapfi-single.js');

const receive = self.onmessage;
const budgets = [0, 3500, 2500, 1700, 1150, 800];
self.onmessage = ({data}) => {
  const {board, color, level} = data;
  const send = command => receive({data: command});
  send('START 15');
  send('INFO rule 0');
  send('INFO timeout_turn ' + budgets[level]);
  send('INFO time_left 600000');
  send('INFO max_memory 67108864');
  const position = ['BOARD'];
  for (let point = 0; point < board.length; point++) {
    if (board[point]) position.push((point % 15) + ',' + Math.floor(point / 15) + ',' + (board[point] === color ? 1 : 2));
  }
  position.push('DONE');
  send(position.join('\n'));
};
