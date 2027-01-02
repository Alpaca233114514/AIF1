"""Bridge native swept contacts to the existing sporting reviews."""
from contacts import Contacts

PARTS = ("front_wing","rear_wing","FL","FR","RL","RR")


def label(index):
    return PARTS[index] if index>=0 else "body"


def describe(trace, time, normal, impulse, part, other=None):
    contact = dict(at=round(time,6), part=label(part), closing=round(normal,3),
                   impulse_ns=round(impulse,2))
    if other is not None:
        contact["other"] = other
    trace.setdefault("impacts",[]).append(contact)


class RigidContacts(Contacts):
    def resolve(self,i,front,v,left,ds,traces):
        # The native impulse has already been applied to both bodies.
        return v,left,ds

    def sides(self,moves,traces,states,bounds=None):
        g = self.control.game
        grid = g.engine.grid
        if len(moves)<2 or not grid.hits:
            return
        actual, moves = moves, grid.free_moves
        touched = set()
        reported = set()
        for event in grid.impacts[:grid.hits]:
            i,j = int(event.a),int(event.b)
            if (i,j) in reported:
                for seat,part,other in ((i,int(event.part_a),j),(j,int(event.part_b),i)):
                    describe(traces[seat],event.time,event.closing,event.impulse,part,other)
                continue
            reported.add((i,j))
            # Review the free paths before committing any separation. This
            # preserves the distinction between a squeeze and being pushed.
            if self.gap(self.previous[i],self.previous[j])>0:
                i,j = j,i
            a,b = self.previous[i],self.previous[j]
            width = .5*(a["width"]+b["width"])
            start = a["left"]-b["left"]
            end = moves[i].left-moves[j].left
            reason = "contact"
            if self.gap(b,a)>=.5*(a["length"]+b["length"])-1.e-6:
                if self.control.duels:
                    reason = self.control.duels.longitudinal(i,j,start,end,width)
                    if reason=="contact" and getattr(g,"race_safety",False) and not touched.intersection((i,j)):
                        parts = (event.part_a,event.part_b) if event.a==i else (event.part_b,event.part_a)
                        if parts==(0,1) and self.control.duels.powered_rear_hit(i,j,start,end,width):
                            reason = "rear_end"
                    if self.control.stewarding in ("contact-4","contact-5","contact-6") and abs(start)<width and a["v"]>b["v"]:
                        self.control.duels.rear_impact(i,j,moves[j].speed,actual[j].speed)
                    if j in touched and reason=="rear_end":
                        reason = "contact"
                elif abs(start)<width-.2 and a["v"]-b["v"]>=10 and b["v"]>2:
                    reason = "rear_end"
            else:
                pair = (i,j,width) if start>0 else (j,i,width)
                if self.control.duels:
                    self.control.duels.predict(*pair,moves,traces)
                candidate = self.control.squeeze_pair(*pair,moves)
                if candidate:
                    self.control.candidates.append(candidate)
            if getattr(g,"impact_review",False) and self.control.duels:
                reason = self.control.duels.impact(i,j,reason,event,width,grid)
            k = min(3,int(event.time*4))
            path = grid.outputs[i].path3d
            position = path[k].s+(path[k+1].s-path[k].s)*(event.time*4-k)
            self.report(i,j,position,reason)
            for seat,part,other in ((int(event.a),int(event.part_a),int(event.b)),
                                    (int(event.b),int(event.part_b),int(event.a))):
                touched.add(seat)
                traces[seat]["reasons"].add("contact")
                describe(traces[seat],event.time,event.closing,event.impulse,part,other)
