const columns = 'ABCDEFGHJKLMNOPQRST';

module.exports = async function analyze(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  if (req.method !== 'POST') {
    res.setHeader('Allow', 'POST');
    return res.status(405).json({error: 'POST required'});
  }
  const {size, moves} = req.body || {};
  if (![13, 19].includes(size) || !Array.isArray(moves) || moves.length > 1000 ||
      !moves.every((move, i) => {
        if (!Array.isArray(move) || move.length !== 2 || move[0] !== (i % 2 ? 'W' : 'B')) return false;
        const point = move[1];
        if (point === 'pass') return true;
        if (typeof point !== 'string' || !/^[A-T][1-9][0-9]?$/.test(point)) return false;
        return columns.slice(0, size).includes(point[0]) && Number(point.slice(1)) <= size;
      })) {
    return res.status(400).json({error: 'Invalid game record'});
  }

  const endpoint = process.env.KATAGO_ANALYSIS_URL;
  const token = process.env.KATAGO_ANALYSIS_TOKEN;
  if (!endpoint || !token) return res.status(503).json({error: 'Analysis server is not configured'});

  try {
    const url = new URL(endpoint);
    if (url.protocol !== 'https:') throw new Error('HTTPS required');
    const response = await fetch(url, {
      method: 'POST',
      redirect: 'error',
      headers: {'Content-Type': 'application/json', Authorization: 'Bearer ' + token},
      body: JSON.stringify({
        id: 'review', rules: 'aga', komi: 7.5, boardXSize: size, boardYSize: size,
        moves, maxVisits: 64, overrideSettings: {reportAnalysisWinratesAs: 'SIDETOMOVE'}
      }),
      signal: AbortSignal.timeout(20000)
    });
    if (!response.ok) throw new Error('Analysis service failed');
    const data = await response.json();
    if (!Array.isArray(data.moveInfos)) throw new Error('Invalid engine result');
    const recommendations = data.moveInfos.filter(move =>
      typeof move.move === 'string' && Number.isFinite(move.winrate) &&
      move.winrate >= 0 && move.winrate <= 1
    ).slice(0, 3).map(({move, winrate}) => ({move, winrate}));
    return res.status(200).json({moves: recommendations});
  } catch {
    return res.status(502).json({error: 'Analysis unavailable'});
  }
};
