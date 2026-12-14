-- Variant runner (libTAS Lua script, started by runvariants.sh): plays the movie (fast-forward) and, per
-- the plan file PLAN, saves states and replays variants with some frames' z/x inputs cleared. Writes
-- markers into RNG_TRACE_LOG (the TAS Display's RNG tracer log, written by the game):
--   "@@ F"            after each libTAS frame F (from MARKFROM on)
--   "@@ begin ID"     when variant ID starts (right after its state loaded)
--   "@@ end ID"       when variant ID reached its end frame
-- Plan lines (in order):
--   save F                      play on to frame F, save state 1 there
--   variant ID END [f1 f2 ... +F:N ... zF ...]
--                               load state 1, clear the KEYS on frames f1..., insert N empty frames before
--                               movie frame F (frame numbers of the movie; the movie's later frames move
--                               N later), press z on frame F (zF, in addition to the movie's input; frame
--                               of the variant), play to END (a frame of the variant)
--   quit
-- Progress (done IDs) goes to PROGRESS; on a restart, variants already done are skipped.
-- INPUTS: the movie's inputs file; KEYS (default 78 7a, x and z): the keys a variant clears.
-- VARIANT_FILE (optional): gets the ID of the variant playing (runvariants.sh can give up a variant that hangs).
-- Every frame gets its whole input (keys and mouse) from INPUTS: libTAS keeps inputs changed by Lua in the
-- movie in memory, so a variant could otherwise change the frames played after it.
local LOG = os.getenv("RNG_TRACE_LOG")
local PROGRESS = os.getenv("PROGRESS")
local MARKFROM = tonumber(os.getenv("MARKFROM") or "0")
local KEYS = {}
for h in (os.getenv("KEYS") or "78 7a"):gmatch("%x+") do KEYS[#KEYS + 1] = tonumber(h, 16) end

local CLEARS = {}
for _, k in ipairs(KEYS) do CLEARS[k] = true end

local function append(file, text) local o = io.open(file, "a"); o:write(text .. "\n"); o:close() end
local function mark(text) if LOG then append(LOG, "@@ " .. text) end end

local done = {}
local pf = io.open(PROGRESS, "r")
if pf then for l in pf:lines() do local id = l:match("^done (%S+)") if id then done[id] = true end end pf:close() end

local plan = {}
for l in io.lines(os.getenv("PLAN")) do
  local w = {}
  for t in l:gmatch("%S+") do w[#w + 1] = t end
  if w[1] == "save" then plan[#plan + 1] = {kind = "save", frame = tonumber(w[2])}
  elseif w[1] == "variant" then
    local clear, inserts, press = {}, {}, {}
    for i = 4, #w do
      local F, N = w[i]:match("^%+(%d+):(%d+)$")
      local P = w[i]:match("^z(%d+)$")
      if F then inserts[#inserts + 1] = {tonumber(F), tonumber(N)}
      elseif P then press[tonumber(P)] = true
      else clear[tonumber(w[i])] = true end
    end
    table.sort(inserts, function(a, b) return a[1] < b[1] end)
    plan[#plan + 1] = {kind = "variant", id = w[2], stop = tonumber(w[3]), clear = clear, inserts = inserts,
                       press = press}
  elseif w[1] == "quit" then plan[#plan + 1] = {kind = "quit"} end
end

-- step: index of the plan item being worked on; mode: "play" (playing to a save frame),
-- "loading" (load requested, waiting for the frame to jump back), "variant" (playing a variant)
local step, mode, saved, current = 1, "play", nil, nil

local function nextStep()
  step = step + 1
  while plan[step] and plan[step].kind == "variant" and done[plan[step].id] do step = step + 1 end
end
-- skip variants already done at the start
step = 0; nextStep()

local function startItem(f)
  local item = plan[step]
  if not item then append(PROGRESS, "done"); runtime.quit(); return end
  if item.kind == "quit" then append(PROGRESS, "done"); runtime.quit()
  elseif item.kind == "save" then mode = "play"
  elseif item.kind == "variant" then
    if saved == nil then append(PROGRESS, "error: variant without save"); runtime.quit(); return end
    local vf = os.getenv("VARIANT_FILE")
    if vf then local o = io.open(vf, "w"); o:write(item.id .. "\n"); o:close() end
    runtime.loadState(1); mode = "loading"; current = item
  end
end

callback.onFrame(function()
  local f = movie.currentFrame()
  if f == 2 then runtime.setFastForward(1) end
  if f >= MARKFROM then mark(f) end
  local item = plan[step]
  if mode == "loading" then
    if f == saved + 1 or f == saved then
      -- the state was loaded (the frame jumped back)
      mode = "variant"; mark("begin " .. current.id)
    end
    -- frames before the load is processed are ignored
  end
  if mode == "play" and item and item.kind == "save" and f >= item.frame then
    runtime.saveState(1); saved = f
    append(PROGRESS, "saved " .. f)
    nextStep(); startItem(f)
    return
  end
  if mode == "variant" and f >= current.stop then
    mark("end " .. current.id)
    append(PROGRESS, "done " .. current.id)
    done[current.id] = true
    nextStep(); startItem(f)
    return
  end
  if mode == "play" and item == nil then append(PROGRESS, "done"); runtime.quit() end
end)

-- The movie's x/z keys per frame (line f + 1 of the movie's inputs file is frame f): libTAS writes inputs
-- changed by Lua into the movie in memory, so each variant sets x/z on all its frames, to the movie's or cleared
local ORIG = {}
local MOUSE = {}   -- frame: {x, y, mode, mask} or nil
do
  local f = 0
  for l in io.lines(os.getenv("INPUTS")) do
    local keys = {}
    local k = l:match("|K([%x:]+)|")
    if k then for h in k:gmatch("%x+") do keys[tonumber(h, 16)] = 1 end end
    ORIG[f] = keys
    local x, y, mode, buttons = l:match("|M(-?%d+):(-?%d+):([AR]):([%.12345]+):")
    if x then
      local mask = 0
      for i = 1, 5 do if buttons:sub(i, i) ~= "." then mask = mask | (1 << (i - 1)) end end
      MOUSE[f] = {tonumber(x), tonumber(y), mode == "R" and 1 or 0, mask}
    end
    f = f + 1
  end
end

local DK1, DK2 = (os.getenv("DEBUGKEYS") or ""):match("(%d+)-(%d+)")
DK1, DK2 = tonumber(DK1), tonumber(DK2)

callback.onInput(function()
  local f = movie.currentFrame()
  if DK1 and f >= DK1 and f <= DK2 then
    append(PROGRESS, "keys " .. f .. " z" .. input.getKey(0x7a) .. " x" .. input.getKey(0x78) .. " mode " .. mode)
  end
  -- every frame gets its whole input from the movie file (libTAS keeps inputs changed by Lua in the movie in
  -- memory, so earlier variants may have changed any frame)
  local cur = (mode == "variant" and current) or {inserts = {}, clear = {}, press = {}}
  if #cur.inserts == 0 or f < cur.inserts[1][1] then
    input.clear()
    for k, _ in pairs(ORIG[f] or {}) do
      if not cur.clear[f] or not CLEARS[k] then input.setKey(k, 1) end
    end
    if cur.press[f] then input.setKey(0x7a, 1) end
    local m = MOUSE[f]
    if m then
      input.setMouseCoords(m[1], m[2], m[3])
      for b = 0, 4 do if m[4] & (1 << b) ~= 0 then input.setMouseButtons(b, 1) end end
    end
    return
  end
  current = cur
  -- frames from the first insertion on: the movie's frame src, or an inserted empty frame
  local src, empty = f, false
  for _, ins in ipairs(current.inserts) do
    if f >= ins[1] + ins[2] then src = src - ins[2]
    elseif f >= ins[1] then empty = true; src = ins[1] - 1 + (src - f) end
  end
  input.clear()
  if not empty then
    for k, _ in pairs(ORIG[src] or {}) do
      if not current.clear[f] or not CLEARS[k] then input.setKey(k, 1) end
    end
  end
  if current.press[f] then input.setKey(0x7a, 1) end
  local m = MOUSE[src]
  if m then
    input.setMouseCoords(m[1], m[2], m[3])
    if not empty then for b = 0, 4 do if m[4] & (1 << b) ~= 0 then input.setMouseButtons(b, 1) end end end
  end
end)
