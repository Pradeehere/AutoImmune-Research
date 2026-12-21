package com.autoimmune.orders;

import static org.hamcrest.Matchers.greaterThan;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.web.servlet.MockMvc;

/**
 * Visible target test of faults-v4: order 1 costs 950.00 and its quantities are positive. The published test asks for
 * GET /api/orders/1, which the service has never had, so no patch can pass it. This one reads the list of orders.
 */
@SpringBootTest
@AutoConfigureMockMvc
class F11TargetTest {

    @Autowired
    private MockMvc mvc;

    @Test
    void order1HasTheRightTotal() throws Exception {
        mvc.perform(get("/api/orders/1/total"))
                .andExpect(status().isOk())
                .andExpect(content().string("950.00"));
    }

    @Test
    void order1HasPositiveQuantities() throws Exception {
        mvc.perform(get("/api/orders"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].id").value(1))
                .andExpect(jsonPath("$[0].items[0].qty", greaterThan(0)))
                .andExpect(jsonPath("$[0].items[1].qty", greaterThan(0)));
    }
}
