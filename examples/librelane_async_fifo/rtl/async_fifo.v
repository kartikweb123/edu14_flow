// Asynchronous FIFO using two EDU14 single-port SRAM macros.
//
// Each EDU14 SRAM has one clock, so the write and read domains each own an
// SRAM. A two-phase request/acknowledge handshake copies completed entries from
// the write-domain SRAM to the read-domain SRAM in FIFO order. The handshake
// registers are protected by two-flop synchronizers and Gray-coded pointers.
// Transfer throughput is intentionally below one word per cycle because a
// single 2-phase transfer must complete for each word.
//
// EDU14 has no asynchronous-reset DFFs, so wrst_n and rrst_n are active-low
// synchronous resets in their respective clock domains.

module async_fifo (
    input  wire       wclk,
    input  wire       wrst_n,
    input  wire       wr_en,
    input  wire [7:0] wdata,
    output wire       wfull,

    input  wire       rclk,
    input  wire       rrst_n,
    input  wire       rd_en,
    output wire [7:0] rdata,
    output wire       rempty
);
    localparam ADDR_WIDTH = 8;
    localparam PTR_WIDTH = ADDR_WIDTH + 1;

    // Write-domain pointers and full flag.
    reg  [PTR_WIDTH-1:0] wbin;
    reg  [PTR_WIDTH-1:0] wgray;
    reg                  wfull_reg;
    reg  [PTR_WIDTH-1:0] wq1_rgray;
    reg  [PTR_WIDTH-1:0] wq2_rgray;

    wire                 winc;
    wire [PTR_WIDTH-1:0] wbin_next;
    wire [PTR_WIDTH-1:0] wgray_next;
    wire [PTR_WIDTH-1:0] wfull_compare;
    wire                 wfull_next;

    assign winc          = wr_en && !wfull_reg;
    assign wbin_next     = wbin + (winc ? {{(PTR_WIDTH-1){1'b0}}, 1'b1}
                                        : {PTR_WIDTH{1'b0}});
    assign wgray_next    = (wbin_next >> 1) ^ wbin_next;
    assign wfull_compare = {
        ~wq2_rgray[PTR_WIDTH-1:PTR_WIDTH-2],
         wq2_rgray[PTR_WIDTH-3:0]
    };
    assign wfull_next    = (wgray_next == wfull_compare);
    assign wfull         = wfull_reg;

    // Read-domain pointers and empty flag.
    reg  [PTR_WIDTH-1:0] rbin;
    reg  [PTR_WIDTH-1:0] rgray;
    reg  [PTR_WIDTH-1:0] cbin;
    reg                  rempty_reg;

    wire                 copy_write_r;
    wire                 rinc;
    wire [PTR_WIDTH-1:0] rbin_next;
    wire [PTR_WIDTH-1:0] rgray_next;
    wire [PTR_WIDTH-1:0] cbin_next;
    wire                 rempty_next;

    // Cross-domain handshake state.
    reg  [PTR_WIDTH-1:0] xbin;
    reg  [7:0]           xdata;
    reg                  req_toggle;
    reg                  copy_pending;
    reg                  copy_inflight;

    reg                  rq1_req;
    reg                  rq2_req;
    reg                  ack_toggle;
    reg                  wa1_ack;
    reg                  wa2_ack;

    wire                 copy_idle;
    wire                 copy_read_fire;
    wire                 copy_done;

    wire [7:0]           wmem_q;
    wire [7:0]           rmem_q;
    wire                 wmem_ce;
    wire                 wmem_we;
    wire [7:0]           wmem_a;
    wire                 rmem_ce;
    wire                 rmem_we;
    wire [7:0]           rmem_a;

    assign copy_idle      = !copy_pending && !copy_inflight;
    assign copy_read_fire = copy_idle && (xbin != wbin) && !winc;
    assign copy_done      = copy_inflight && (wa2_ack == req_toggle);

    assign wmem_ce = winc || copy_read_fire;
    assign wmem_we = winc;
    assign wmem_a  = winc ? wbin[ADDR_WIDTH-1:0]
                          : xbin[ADDR_WIDTH-1:0];

    assign copy_write_r = (rq2_req != ack_toggle);
    assign rinc         = rd_en && !rempty_reg && !copy_write_r;
    assign rbin_next    = rbin + (rinc ? {{(PTR_WIDTH-1){1'b0}}, 1'b1}
                                      : {PTR_WIDTH{1'b0}});
    assign rgray_next   = (rbin_next >> 1) ^ rbin_next;
    assign cbin_next    = cbin + (copy_write_r
                                  ? {{(PTR_WIDTH-1){1'b0}}, 1'b1}
                                  : {PTR_WIDTH{1'b0}});
    assign rempty_next  = (rbin_next == cbin_next);
    assign rempty       = rempty_reg;

    assign rmem_ce = copy_write_r || rinc;
    assign rmem_we = copy_write_r;
    assign rmem_a  = copy_write_r ? cbin[ADDR_WIDTH-1:0]
                                  : rbin[ADDR_WIDTH-1:0];
    assign rdata   = rmem_q;

    // Write-domain pointer update and read-pointer synchronizer.
    always @(posedge wclk) begin
        if (!wrst_n) begin
            wbin       <= {PTR_WIDTH{1'b0}};
            wgray      <= {PTR_WIDTH{1'b0}};
            wfull_reg  <= 1'b0;
            wq1_rgray  <= {PTR_WIDTH{1'b0}};
            wq2_rgray  <= {PTR_WIDTH{1'b0}};
        end else begin
            wbin       <= wbin_next;
            wgray      <= wgray_next;
            wfull_reg  <= wfull_next;
            wq1_rgray  <= rgray;
            wq2_rgray  <= wq1_rgray;
        end
    end

    // Copy engine: read one completed entry from the write SRAM, hold it
    // stable, toggle request, and advance only after the read-domain ack.
    always @(posedge wclk) begin
        if (!wrst_n) begin
            xbin          <= {PTR_WIDTH{1'b0}};
            xdata         <= 8'h00;
            req_toggle    <= 1'b0;
            copy_pending  <= 1'b0;
            copy_inflight <= 1'b0;
        end else begin
            if (copy_read_fire) begin
                copy_pending <= 1'b1;
            end

            if (copy_pending) begin
                xdata         <= wmem_q;
                req_toggle    <= ~req_toggle;
                copy_pending  <= 1'b0;
                copy_inflight <= 1'b1;
            end

            if (copy_done) begin
                xbin          <= xbin + {{(PTR_WIDTH-1){1'b0}}, 1'b1};
                copy_inflight <= 1'b0;
            end
        end
    end

    // Read-domain pointer update, request synchronizer, and handshake ack.
    always @(posedge rclk) begin
        if (!rrst_n) begin
            rbin       <= {PTR_WIDTH{1'b0}};
            rgray      <= {PTR_WIDTH{1'b0}};
            cbin       <= {PTR_WIDTH{1'b0}};
            rempty_reg <= 1'b1;
            rq1_req    <= 1'b0;
            rq2_req    <= 1'b0;
            ack_toggle <= 1'b0;
        end else begin
            rbin       <= rbin_next;
            rgray      <= rgray_next;
            cbin       <= cbin_next;
            rempty_reg <= rempty_next;
            rq1_req    <= req_toggle;
            rq2_req    <= rq1_req;
            if (copy_write_r) begin
                ack_toggle <= rq2_req;
            end
        end
    end

    // Acknowledge synchronizer back into the write domain.
    always @(posedge wclk) begin
        if (!wrst_n) begin
            wa1_ack <= 1'b0;
            wa2_ack <= 1'b0;
        end else begin
            wa1_ack <= ack_toggle;
            wa2_ack <= wa1_ack;
        end
    end

    SRAM_256X8 u_wmem (
        .CLK (wclk),
        .CE  (wmem_ce),
        .WE  (wmem_we),
        .A   (wmem_a),
        .D   (wdata),
        .Q   (wmem_q)
    );

    SRAM_256X8 u_rmem (
        .CLK (rclk),
        .CE  (rmem_ce),
        .WE  (rmem_we),
        .A   (rmem_a),
        .D   (xdata),
        .Q   (rmem_q)
    );
endmodule
