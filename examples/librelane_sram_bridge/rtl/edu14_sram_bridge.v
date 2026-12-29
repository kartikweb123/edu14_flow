module edu14_sram_bridge (
    input  wire       src_clk,
    input  wire       src_rst_n,
    input  wire       dst_clk,
    input  wire       dst_rst_n,

    input  wire       go,
    input  wire [7:0] src_start,
    input  wire [8:0] dst_start,
    input  wire [7:0] length,
    output reg        src_busy,
    output reg        done,
    output wire       dst_busy,

    input  wire       src_load_en,
    input  wire [7:0] src_load_addr,
    input  wire [7:0] src_load_data,

    input  wire       dst_read_en,
    input  wire [8:0] dst_read_addr,
    output wire [7:0] dst_read_data
);
    localparam [1:0] ST_IDLE    = 2'd0;
    localparam [1:0] ST_ISSUE   = 2'd1;
    localparam [1:0] ST_CAPTURE = 2'd2;
    localparam [1:0] ST_WAIT    = 2'd3;

    reg [1:0] src_state;
    reg [7:0] src_base;
    reg [8:0] dst_base;
    reg [8:0] total_words;
    reg [8:0] word_index;

    reg [7:0] mailbox_data;
    reg [8:0] mailbox_addr;
    reg       req_toggle;
    reg       src_ack_sync1;
    reg       src_ack_sync2;

    reg       dst_req_sync1;
    reg       dst_req_sync2;
    reg       dst_ack_toggle;
    reg       dst_ce_reg;
    reg       dst_we_reg;
    reg [8:0] dst_ctrl_addr;
    reg [7:0] dst_ctrl_data;

    wire [7:0] src_q;
    wire [7:0] dst_q;
    wire       src_ce;
    wire       src_we;
    wire [7:0] src_addr;
    wire       dst_ce;
    wire       dst_we;
    wire [8:0] dst_addr;

    assign src_ce = src_busy ? (src_state == ST_ISSUE) : src_load_en;
    assign src_we = !src_busy && src_load_en;
    assign src_addr = src_busy
        ? (src_base + word_index[7:0])
        : src_load_addr;

    assign dst_busy = dst_ce_reg || (dst_req_sync2 != dst_ack_toggle);
    assign dst_ce = dst_ce_reg || (dst_read_en && !dst_busy);
    assign dst_we = dst_ce_reg && dst_we_reg;
    assign dst_addr = dst_ce_reg ? dst_ctrl_addr : dst_read_addr;
    assign dst_read_data = dst_q;

    SRAM_256X8 u_src (
        .CLK (src_clk),
        .CE  (src_ce),
        .WE  (src_we),
        .A   (src_addr),
        .D   (src_load_data),
        .Q   (src_q)
    );

    SRAM_512X8 u_dst (
        .CLK (dst_clk),
        .CE  (dst_ce),
        .WE  (dst_we),
        .A   (dst_addr),
        .D   (dst_ctrl_data),
        .Q   (dst_q)
    );

    always @(posedge src_clk) begin
        if (!src_rst_n) begin
            src_state    <= ST_IDLE;
            src_busy     <= 1'b0;
            done         <= 1'b0;
            src_base     <= 8'h00;
            dst_base     <= 9'h000;
            total_words  <= 9'd0;
            word_index   <= 9'd0;
            mailbox_data <= 8'h00;
            mailbox_addr <= 9'h000;
            req_toggle   <= 1'b0;
            src_ack_sync1 <= 1'b0;
            src_ack_sync2 <= 1'b0;
        end else begin
            src_ack_sync1 <= dst_ack_toggle;
            src_ack_sync2 <= src_ack_sync1;

            case (src_state)
                ST_IDLE: begin
                    src_busy <= 1'b0;
                    if (go) begin
                        src_base    <= src_start;
                        dst_base    <= dst_start;
                        total_words <= (length == 8'd0)
                            ? 9'd256
                            : {1'b0, length};
                        word_index  <= 9'd0;
                        done        <= 1'b0;
                        src_busy    <= 1'b1;
                        src_state   <= ST_ISSUE;
                    end
                end

                ST_ISSUE: begin
                    src_state <= ST_CAPTURE;
                end

                ST_CAPTURE: begin
                    mailbox_data <= src_q;
                    mailbox_addr <= dst_base + word_index;
                    req_toggle   <= ~req_toggle;
                    src_state    <= ST_WAIT;
                end

                ST_WAIT: begin
                    if (src_ack_sync2 == req_toggle) begin
                        if (word_index + 9'd1 >= total_words) begin
                            src_busy  <= 1'b0;
                            done      <= 1'b1;
                            src_state <= ST_IDLE;
                        end else begin
                            word_index <= word_index + 9'd1;
                            src_state  <= ST_ISSUE;
                        end
                    end
                end

                default: begin
                    src_state <= ST_IDLE;
                    src_busy  <= 1'b0;
                end
            endcase
        end
    end

    always @(posedge dst_clk) begin
        if (!dst_rst_n) begin
            dst_req_sync1 <= 1'b0;
            dst_req_sync2 <= 1'b0;
            dst_ack_toggle <= 1'b0;
            dst_ce_reg <= 1'b0;
            dst_we_reg <= 1'b0;
            dst_ctrl_addr <= 9'h000;
            dst_ctrl_data <= 8'h00;
        end else begin
            dst_req_sync1 <= req_toggle;
            dst_req_sync2 <= dst_req_sync1;

            if (dst_ce_reg) begin
                dst_ce_reg    <= 1'b0;
                dst_we_reg    <= 1'b0;
                dst_ack_toggle <= dst_req_sync2;
            end else if (dst_req_sync2 != dst_ack_toggle) begin
                dst_ctrl_addr <= mailbox_addr;
                dst_ctrl_data <= mailbox_data;
                dst_ce_reg    <= 1'b1;
                dst_we_reg    <= 1'b1;
            end
        end
    end
endmodule
