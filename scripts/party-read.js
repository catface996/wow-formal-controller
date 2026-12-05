// Codemode entry: evaluate this file, then call the returned function with 'look' or 'status'.
// Read-only: the mode allowlist is checked before any WoW MCP call.
(async function partyRead(mode = 'look') {
  if (mode !== 'look' && mode !== 'status') throw new Error('Expected look or status');
  const party = [ ['Owentank', 'b'], ['Owenlight', 'a'], ['Owenheal', 'c'], ['Owenfrost', 'd'], ['Owenblade', 'e'] ];
  const startedAt = new Date().toISOString();
  const started = Date.now();
  const results = await Promise.allSettled(party.map(async ([, channel]) => {
    const reply = await tools['mcp__wow_owenz' + channel + '__' + mode]({});
    const raw = reply.content?.find(x => x.type === 'text')?.text;
    if (reply.isError) throw new Error(raw || 'MCP read failed');
    const data = reply.structuredContent ?? JSON.parse(raw);
    if (mode === 'look' ? !Array.isArray(data?.entities) : typeof data?.combat !== 'boolean') {
      throw new Error('Unexpected ' + mode + ' reply');
    }
    return { receivedAt: new Date().toISOString(), data };
  }));
  const characters = {}, entities = new Map(), errors = {};
  for (const [i, result] of results.entries()) {
    const name = party[i][0];
    if (result.status === 'rejected') { errors[name] = String(result.reason); continue; }
    const {receivedAt, data} = result.value;
    if (mode === 'status') { characters[name] = {receivedAt, ...data}; continue; }
    const {entities: sightings, ...view} = data;
    characters[name] = {receivedAt, ...view, seenCount: sightings.length};
    for (const [index, sighting] of sightings.entries()) {
      // Opaque IDs must not be converted to JS numbers. Unidentified sightings stay separate.
      const key = sighting.id == null ? 'unknown:' + name + ':' + index : String(sighting.id);
      if (!entities.has(key)) entities.set(key, {id: sighting.id ?? null, name: sighting.name, seenBy: {}});
      entities.get(key).seenBy[name] = sighting; // distance, target, visibility and interaction rights are local
    }
  }
  return { mode, startedAt, elapsedMs: Date.now() - started, complete: !Object.keys(errors).length,
    characters, errors, ...(mode === 'look' ? {entities: [...entities.values()]} : {}) };
})
