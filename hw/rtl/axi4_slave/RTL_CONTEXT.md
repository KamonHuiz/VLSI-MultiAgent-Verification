# AXI4 Memory-Mapped Slave — RTL Context

> Handoff context for the verification-planning agents and for whoever writes
> the testbench. Describes **what was built, how it is structured, and exactly
> what is / isn't in scope** so a verification plan can target the right things.
> RTL spec reference: **AMBA AXI, ARM IHI0022C** (`data/specs/`).

---

## 1. What this IP is

A synthesizable-style **AXI4 full, memory-mapped slave** backed by a simple
word memory. A master issues burst reads/writes over the 5 AXI channels; the
slave streams the beats to/from memory and returns responses. Difficulty was
deliberately targeted at ~70% of a "real" production slave — enough protocol
depth to be a meaningful verification target (bursts, narrow transfers,
strobes, error responses, register slices) without the parts that explode
complexity (multi-outstanding reordering, coherency, exclusive access).

---

## 2. How the RTL is split into files (industry practice)

**Standard EDA practice is one module per file, file named after the module,
grouped in a per-IP folder, with shared constants in a package.** That is what
this repo does — it keeps modules independently compilable/reusable, makes
version control diffs clean, and lets a tool pick up a module by filename. A
single mega-file is only used for tiny throwaway blocks.

```
hw/rtl/axi4_slave/
├── axi4_slave_pkg.sv     # package: burst-type & response-code constants
├── axi_skid_buffer.sv    # reusable register slice (VALID/READY, 2-deep)
├── axi4_addr_gen.sv      # per-beat burst address generator (INCR/WRAP/FIXED)
├── axi4_slave_mem.sv     # behavioural 1W/1R word memory (byte-strobed write)
├── axi4_slave_write.sv   # write engine: AW / W / B  channels
├── axi4_slave_read.sv    # read engine:  AR / R      channels
└── axi4_slave_top.sv     # top: skid slices + write + read + memory
```

Compile order (package first, top last) is encoded in `hw/sim/run.do` and the
`hw/sim/Makefile`.

---

## 3. Module descriptions

| Module | Role | Key points |
|---|---|---|
| `axi4_slave_pkg` | Shared constants | `BURST_FIXED/INCR/WRAP` (Table 4-3), `RESP_OKAY/EXOKAY/SLVERR/DECERR` (Table 7-1). |
| `axi_skid_buffer` | Reusable register slice | Generic `WIDTH`, fully registered forward+backward path, 2 storage slots → full throughput with a 1-cycle downstream stall. Instantiated on the **AW** and **AR** channels in the top. |
| `axi4_addr_gen` | Burst address sequencer | Implements IHI0022C §4.5: `Number_Bytes=2^SIZE`, aligned address, INCR increment, WRAP wrap-boundary (power-of-two mask), FIXED constant. `load` captures a transaction; `step` advances one beat. |
| `axi4_slave_mem` | Behavioural memory | `DATA_WIDTH`-wide words, `DEPTH` deep. **Synchronous** byte-strobed write, **asynchronous** read (data same cycle → simple read datapath). |
| `axi4_slave_write` | Write engine (FSM: IDLE→DATA→RESP) | Accepts AW, streams W beats into memory via `WSTRB`, steps the address per beat, returns a single **B** response with `BID=AWID` and OKAY / SLVERR. |
| `axi4_slave_read` | Read engine (FSM: IDLE→DATA) | Accepts AR, streams **R** beats from memory, sets `RLAST` on the final beat, `RID=ARID`, per-beat `RRESP` (OKAY / SLVERR). |
| `axi4_slave_top` | Integration | Full `s_axi_*` slave port list; wires AW/AR skid slices, the two engines, and the shared memory (1 write port + 1 read port). |

---

## 4. Feature scope (the important part for verification)

### Supported / implemented
- Full 5-channel AXI4 with **VALID/READY** handshake on every channel.
- Burst types: **INCR, WRAP, FIXED** with correct per-beat addressing.
- 8-bit `AxLEN` (AXI4 up to 256 beats; WRAP restricted to 2/4/8/16 beats).
- `AxSIZE` **narrow transfers** (byte lanes handled via `WSTRB` on writes; reads
  return the full addressed word for the master to lane-select).
- **`WSTRB`** byte-enable writes.
- **ID reflection**: `BID=AWID`, `RID=ARID`.
- **`WLAST` / `RLAST`** handling.
- Response codes: **OKAY** on success, **SLVERR** for any beat addressing
  outside `MEM_DEPTH`.
- **Register slices** (skid buffers) on the address channels.
- Concurrent read and write (independent engines share the memory).

### Deliberately NOT in scope (documented simplifications, not bugs)
- **Single outstanding transaction per direction** — no multiple-outstanding,
  no out-of-order completion by ID, no write-data interleaving.
- **Exclusive access** (AxLOCK / EXOKAY) — `AxLOCK` accepted and ignored.
- **`AxCACHE` / `AxPROT`** — accepted and ignored (plain SRAM slave).
- **`AxQOS` / `AxREGION`** — not present on the port list.
- **Low-power interface**, unaligned-transfer lane math beyond WSTRB, and
  DECERR generation (that is an interconnect responsibility).

---

## 5. Parameters (all on `axi4_slave_top`)

| Parameter | Default | Meaning |
|---|---|---|
| `ADDR_WIDTH` | 32 | Byte-address width. |
| `DATA_WIDTH` | 32 | Data bus width (bytes = `DATA_WIDTH/8`). |
| `ID_WIDTH` | 4 | Transaction ID width. |
| `MEM_DEPTH` | 1024 | Number of `DATA_WIDTH`-wide words (byte range = `MEM_DEPTH*DATA_WIDTH/8`). |

Reset is **active-low** (`aresetn`), single clock `aclk`.

---

## 6. Corner cases a verification plan should target

These follow directly from the design and are the natural testcases / assertion
targets for the planning agents:

- **Handshake legality**: VALID must not wait for READY; VALID stable until
  handshake; per-channel independence.
- **Burst addressing**: INCR increment = `2^SIZE`; WRAP boundary correctness at
  2/4/8/16 beats; FIXED address constancy; narrow (`SIZE < bus`) bursts.
- **Strobes**: partial-word writes via `WSTRB` (including all-zero strobes —
  master may disable writing but must complete the burst).
- **Last-beat signalling**: `WLAST` alignment with `AWLEN`; `RLAST` exactly on
  the final read beat.
- **ID reflection**: `BID==AWID`, `RID==ARID` across interleaved-in-time
  read/write.
- **Error response**: `SLVERR` when (and only when) a beat addresses
  `>= MEM_DEPTH`; response otherwise OKAY.
- **Backpressure**: stall each channel's READY for N cycles (exercises the skid
  slices) and confirm no beat is dropped or duplicated.
- **Data integrity**: write-then-read across all burst types returns the same
  bytes.

---

## 7. Build / compile check

No testbench yet (that is the verification phase). To confirm the RTL compiles
and elaborates cleanly in QuestaSim:

```powershell
# Windows
powershell -ExecutionPolicy Bypass -File hw\sim\run.ps1
```
```bash
# Linux / WSL
cd hw/sim && make lint
```

Validated on **QuestaSim 10.2c**: all 7 modules compile and `axi4_slave_top`
elaborates with no errors.
