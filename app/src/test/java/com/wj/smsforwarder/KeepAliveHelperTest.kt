package com.wj.smsforwarder

import com.wj.smsforwarder.KeepAliveHelper.Brand
import org.junit.Assert.assertEquals
import org.junit.Test

class KeepAliveHelperTest {
    @Test
    fun routesManufacturerAndSubBrandToSettingsFamily() {
        val brands = mapOf(
            Brand.XIAOMI to listOf("Xiaomi", "Redmi", "POCO"),
            Brand.HUAWEI to listOf("HUAWEI"),
            Brand.HONOR to listOf("HONOR", "HiHonor"),
            Brand.OPPO to listOf("OPLUS", "OPPO", "OnePlus", "realme"),
            Brand.VIVO to listOf("vivo", "iQOO"),
            Brand.MEIZU to listOf("Meizu"),
            Brand.SAMSUNG to listOf("samsung"),
            Brand.OTHER to listOf("Google", "Motorola", "Sony", "HMD", "ZTE", "nubia",
                "Nothing", "ASUS", "TECNO", "Infinix", "itel", "Fairphone", "unknown", "")
        )
        for ((family, names) in brands) {
            for (name in names) {
                assertEquals(name, family, KeepAliveHelper.brand(name, ""))
                assertEquals(name, family, KeepAliveHelper.brand("", name))
            }
        }
        assertEquals(Brand.HUAWEI, KeepAliveHelper.brand("HUAWEI", "HONOR"))
    }
}
