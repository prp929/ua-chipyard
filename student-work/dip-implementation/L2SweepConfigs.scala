package chipyard

import org.chipsalliance.cde.config.Config

class L2SweepConfig(capacityKB: Int, policy: String, throttle: Int, leaders: Int)
    extends Config(
  new freechips.rocketchip.subsystem.WithInclusiveCacheDIPParameters(throttle, leaders) ++
  new freechips.rocketchip.subsystem.WithInclusiveCachePolicy(policy) ++
  new freechips.rocketchip.subsystem.WithNBanks(1) ++
  new freechips.rocketchip.subsystem.WithCacheBlockBytes(64) ++
  new freechips.rocketchip.subsystem.WithInclusiveCache(nBanks = 1, nWays = 4, capacityKB = capacityKB) ++
  new freechips.rocketchip.rocket.WithNHugeCores(1) ++
  new chipyard.config.AbstractConfig)

class L2SweepLRU256 extends L2SweepConfig(256, "lru", 32, 32)
class L2SweepLRU2048 extends L2SweepConfig(2048, "lru", 32, 32)

class L2SweepBIP256T16 extends L2SweepConfig(256, "bip", 16, 32)
class L2SweepBIP256T32 extends L2SweepConfig(256, "bip", 32, 32)
class L2SweepBIP256T64 extends L2SweepConfig(256, "bip", 64, 32)
class L2SweepBIP2048T16 extends L2SweepConfig(2048, "bip", 16, 32)
class L2SweepBIP2048T32 extends L2SweepConfig(2048, "bip", 32, 32)
class L2SweepBIP2048T64 extends L2SweepConfig(2048, "bip", 64, 32)

class L2SweepDIP256T16S16 extends L2SweepConfig(256, "dip", 16, 16)
class L2SweepDIP256T16S32 extends L2SweepConfig(256, "dip", 16, 32)
class L2SweepDIP256T16S64 extends L2SweepConfig(256, "dip", 16, 64)
class L2SweepDIP256T32S16 extends L2SweepConfig(256, "dip", 32, 16)
class L2SweepDIP256T32S32 extends L2SweepConfig(256, "dip", 32, 32)
class L2SweepDIP256T32S64 extends L2SweepConfig(256, "dip", 32, 64)
class L2SweepDIP256T64S16 extends L2SweepConfig(256, "dip", 64, 16)
class L2SweepDIP256T64S32 extends L2SweepConfig(256, "dip", 64, 32)
class L2SweepDIP256T64S64 extends L2SweepConfig(256, "dip", 64, 64)
class L2SweepDIP2048T16S16 extends L2SweepConfig(2048, "dip", 16, 16)
class L2SweepDIP2048T16S32 extends L2SweepConfig(2048, "dip", 16, 32)
class L2SweepDIP2048T16S64 extends L2SweepConfig(2048, "dip", 16, 64)
class L2SweepDIP2048T32S16 extends L2SweepConfig(2048, "dip", 32, 16)
class L2SweepDIP2048T32S32 extends L2SweepConfig(2048, "dip", 32, 32)
class L2SweepDIP2048T32S64 extends L2SweepConfig(2048, "dip", 32, 64)
class L2SweepDIP2048T64S16 extends L2SweepConfig(2048, "dip", 64, 16)
class L2SweepDIP2048T64S32 extends L2SweepConfig(2048, "dip", 64, 32)
class L2SweepDIP2048T64S64 extends L2SweepConfig(2048, "dip", 64, 64)
